import stripe
import os
import io
import time
import shutil
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import or_
from typing import Optional, List
from decimal import Decimal, ROUND_HALF_UP
from app.models.database_models import User, Book, LoanPurchase
from app.core.database import get_db
from app.schemas.schemas import BookCreate, BookResponse, TransactionResponse, BookUpdate, MyTransactionResponse
from app.services.repository import book_repo, category_repo, transaction_repo
from PIL import Image
from dotenv import load_dotenv
from app.core.security import get_current_user, get_current_admin_user, is_admin
from app.core.logger import logger

load_dotenv()

stripe.api_key = os.getenv("STRIPE_SECRET_KEY")

if not stripe.api_key:
    raise ValueError("STRIPE_SECRET_KEY is missing from the .env file!")

FILES_DIR = "uploads/files"
os.makedirs(FILES_DIR, exist_ok=True)

MAX_FILE_SIZE_MB = 12
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024

STRIPE_CHECKOUT_MINUTES = 31
PENDING_PURCHASE_MINUTES = 35

STORED_FILES_PREFIX = "uploads/"


def get_site_url(request: Request) -> str:
    configured_url = os.getenv("APP_BASE_URL")
    if configured_url:
        return configured_url.rstrip("/")

    scheme = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("host", request.url.netloc)
    return f"{scheme}://{host}"

EBOOK_PRICE_SHARE = Decimal("0.5")

def get_ebook_price(printed_price: Decimal) -> Decimal:
    return (printed_price * EBOOK_PRICE_SHARE).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def remove_stored_file(file_url: Optional[str]) -> None:
    if not file_url:
        return

    file_path = file_url.lstrip("/")
    if not file_path.startswith(STORED_FILES_PREFIX) or ".." in file_path:
        return

    try:
        if os.path.isfile(file_path):
            os.remove(file_path)
            logger.info(f"FILE DELETED: '{file_path}' was removed from disk.")
    except OSError as error:
        logger.warning(f"Could not delete '{file_path}' from disk: {error}")


def create_checkout(request: Request, db: Session, book: Book, transaction: LoanPurchase, price: Decimal, product_name: str):
    site_url = get_site_url(request)
    price_in_bani = int((price * 100).to_integral_value(rounding=ROUND_HALF_UP))

    try:
        return stripe.checkout.Session.create(
            line_items=[{
                'price_data': {
                    'currency': 'ron',
                    'product_data': {
                        'name': product_name,
                        'description': f"Author: {book.author_name}"
                    },
                    'unit_amount': price_in_bani,
                },
                'quantity': 1,
            }],
            mode='payment',
            metadata={'transaction_id': str(transaction.id)},
            expires_at=int(time.time()) + STRIPE_CHECKOUT_MINUTES * 60,
            success_url=f"{site_url}/payment/success?session_id={{CHECKOUT_SESSION_ID}}&transaction_id={transaction.id}",
            cancel_url=f"{site_url}/book/{book.id}?payment=cancelled&transaction_id={transaction.id}"
        )
    except stripe.StripeError as error:
        transaction_repo.release_purchase(db, transaction)
        db.commit()
        logger.warning(f"CHECKOUT FAILED: Stripe could not open the payment page for transaction ID {transaction.id}: {error}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The payment page could not be opened. Please try again."
        )


def checkout_reply(transaction: LoanPurchase, checkout_session) -> dict:
    return {
        "id": transaction.id,
        "user_id": transaction.user_id,
        "book_id": transaction.book_id,
        "type": transaction.type,
        "status": transaction.status,
        "borrowed_at": transaction.borrowed_at,
        "due_date": transaction.due_date,
        "payment_url": checkout_session.url
    }


router = APIRouter(
    prefix="/books",
    tags=["Books Catalog"]
)


@router.get("/my-transactions", response_model=List[MyTransactionResponse])
def get_my_transactions(
    book_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    query = (
        db.query(LoanPurchase, Book)
        .join(Book, Book.id == LoanPurchase.book_id)
        .filter(LoanPurchase.user_id == current_user.id)
    )

    if book_id is not None:
        query = query.filter(LoanPurchase.book_id == book_id)

    rows = query.order_by(LoanPurchase.borrowed_at.desc(), LoanPurchase.id.desc()).all()

    return [
        {
            "id": transaction.id,
            "book_id": book.id,
            "book_title": book.title,
            "book_author": book.author_name,
            "cover_image_url": book.cover_image_url,
            "has_digital_file": bool(book.digital_file_url),
            "type": transaction.type,
            "status": transaction.status,
            "borrowed_at": transaction.borrowed_at,
            "due_date": transaction.due_date,
        }
        for transaction, book in rows
    ]


@router.get("/payment-success")
def payment_success_endpoint(
    session_id: str, 
    transaction_id: int, 
    db: Session = Depends(get_db)
):
    try:
        checkout_session = stripe.checkout.Session.retrieve(session_id)
        
        if checkout_session.payment_status == "paid":
            paid_transaction_id = getattr(checkout_session.metadata, "transaction_id", None)
            if str(paid_transaction_id) != str(transaction_id):
                logger.warning(f"PAYMENT MISMATCH: Checkout session {session_id} was used for transaction ID {transaction_id}, but it belongs to {paid_transaction_id}.")
                raise HTTPException(status_code=400, detail="This payment does not belong to that purchase.")

            transaction = transaction_repo.complete_transaction(db=db, transaction_id=transaction_id)
            
            if not transaction:
                raise HTTPException(status_code=404, detail="Transaction not found.")

            user = db.query(User).filter(User.id == transaction.user_id).first()
            user_email = user.email if user else f"unknown ID ({transaction.user_id})"
            
            amount_paid = (checkout_session.amount_total / 100.0) if checkout_session.amount_total else 0

            logger.info(f"PAYMENT SUCCESS: Payment confirmed for user {user_email} (Amount: {amount_paid} RON, Transaction ID: {transaction_id}).")
            
            return {
                "message": "Payment successful! The e-book is now yours." if transaction.type == "buy_ebook" else "Payment successful! The book is now yours.",
                "type": transaction.type,
                "transaction_id": transaction_id, 
                "status": transaction.status,
                "book_id": transaction.book_id,
                "paid": True
            }
        else:
            return {
                "message": f"The payment has not been completed yet. Current status: {checkout_session.payment_status}",
                "paid": False
            }
            
    except stripe.StripeError as e:
        raise HTTPException(status_code=400, detail=f"Stripe error: {str(e)}")


@router.post("/purchases/{transaction_id}/cancel")
def cancel_purchase_endpoint(
    transaction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    transaction = transaction_repo.cancel_purchase(db=db, user_id=current_user.id, transaction_id=transaction_id)

    if transaction.status != "cancelled":
        return {
            "message": "This purchase can no longer be cancelled.",
            "transaction_id": transaction.id,
            "status": transaction.status
        }

    logger.info(f"PURCHASE CANCELLED: User {current_user.email} cancelled the unpaid purchase with transaction ID {transaction.id}.")

    return {
        "message": "The purchase was cancelled.",
        "transaction_id": transaction.id,
        "status": transaction.status
    }


@router.post("/{book_id}/upload-cover")
def upload_book_cover(
    book_id: int, 
    file: UploadFile = File(...), 
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin_user)
):
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Book not found.")
        
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The file must be an image (.jpg, .png, etc.)")
    
    if not file.filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The file has no name.")
    
    if file.size and file.size > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"The file is too large! The limit is {MAX_FILE_SIZE_MB} MB."
        )
    
    file_extension = os.path.splitext(file.filename)[1].lower()
    file_name = f"cover_{book_id}{file_extension}"
    file_path = f"uploads/covers/{file_name}"
    
    os.makedirs("uploads/covers", exist_ok=True)
    
    try:
        file_bytes = file.file.read()
        
        img = Image.open(io.BytesIO(file_bytes))
        
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGBA")
        elif img.mode != "RGB":
            img = img.convert("RGB")
            
        clean_image = img.copy()
        
        clean_image.save(file_path)
        
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The image is corrupted or contains hidden malicious content (steganography attempt blocked)."
        )
        
    old_cover_url = book.cover_image_url
    book.cover_image_url = f"/{file_path}"
    db.commit()

    if old_cover_url != book.cover_image_url:
        remove_stored_file(old_cover_url)

    logger.info(f"COVER UPLOADED & SECURED: Admin {current_admin.email} uploaded a secure cover image for book ID: {book_id}.")
    
    return {
        "message": "The cover was uploaded and cleaned of metadata successfully!", 
        "cover_url": book.cover_image_url
    }


@router.post("/", response_model=BookResponse, status_code=status.HTTP_201_CREATED)
def create_new_book(
    book_in: BookCreate, 
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin_user)
):
    existing_book = book_repo.get_by_title(db=db, title=book_in.title)
    if existing_book:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, 
            detail="A book with this title already exists."
        )
    
    if not category_repo.get_by_id(db=db, id=book_in.category_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The chosen category does not exist."
        )

    new_book = book_repo.create(db=db, obj_in=book_in)

    logger.info(f"BOOK CREATED: Admin {current_user.email} created a new book titled '{new_book.title}'.")
    return new_book


@router.patch("/{book_id}")
def update_book(
    book_id: int, 
    book_update: BookUpdate, 
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin_user)
):
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")
    
    update_data = book_update.model_dump(exclude_unset=True)

    new_category_id = update_data.get("category_id")
    if new_category_id is not None and not category_repo.get_by_id(db=db, id=new_category_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The chosen category does not exist."
        )
    
    for key, value in update_data.items():
        setattr(book, key, value) 
        
    db.commit()
    db.refresh(book)

    logger.info(f"BOOK UPDATED: Admin {current_admin.email} updated the details for book ID: {book_id}.")
    
    return {"message": "The book was updated successfully!", "book": book}


@router.delete("/{book_id}", status_code=status.HTTP_200_OK)
def delete_book(
    book_id: int, 
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin_user)
):
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail="Book not found."
        )
    
    book_title = book.title
    stored_files = [book.cover_image_url, book.digital_file_url]

    db.delete(book)
    db.commit()

    for file_url in stored_files:
        remove_stored_file(file_url)

    logger.info(f"BOOK DELETED: Admin {current_admin.email} permanently deleted book '{book_title}' (ID: {book_id}).")

    return {"message": f"The book '{book_title}' and its files were deleted successfully!"}


@router.post("/{book_id}/upload-file")
def upload_digital_file(
    book_id: int, 
    file: UploadFile = File(...), 
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin_user)
):
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The uploaded file has no valid name."
        )

    allowed_extensions = [".pdf", ".epub"]
    file_ext = os.path.splitext(file.filename)[1].lower()

    if file_ext not in allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .pdf or .epub files are allowed!"
        )

    file.file.seek(0, os.SEEK_END)
    file_size = file.file.tell()
    file.file.seek(0)

    if file_size > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"The file is too large ({file_size / (1024 * 1024):.1f} MB). The maximum allowed size is {MAX_FILE_SIZE_MB} MB."
        )

    book = db.query(Book).filter(Book.id == book_id).first()

    if not book:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail="Book not found."
        )

    file_path = f"{FILES_DIR}/book_{book_id}{file_ext}"

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    old_file_url = book.digital_file_url
    book.digital_file_url = f"/{file_path}"
    book.is_digital = True

    db.commit()

    if old_file_url != book.digital_file_url:
        remove_stored_file(old_file_url)

    logger.info(f"FILE UPLOADED: Admin {current_admin.email} uploaded a digital file ({file_ext}) for book ID: {book_id}. Size: {file_size / (1024*1024):.2f} MB.")

    return {
        "message": "The file was uploaded successfully!",
        "file_url": book.digital_file_url
    }


@router.get("/{book_id}/download")
def download_digital_file(
    book_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book or not book.digital_file_url:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This book has no digital file."
        )

    user_is_admin = is_admin(current_user, db)

    owns_ebook = db.query(LoanPurchase).filter(
        LoanPurchase.user_id == current_user.id,
        LoanPurchase.book_id == book_id,
        LoanPurchase.type == "buy_ebook",
        LoanPurchase.status == "completed"
    ).first() is not None

    if not user_is_admin and not owns_ebook:
        logger.warning(f"DOWNLOAD DENIED: User {current_user.email} tried to download book ID: {book_id} without owning the e-book.")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied! You need to buy the e-book to download it."
        )

    file_path = book.digital_file_url.lstrip("/")
    if not os.path.isfile(file_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The digital file was not found on the server."
        )

    logger.info(f"FILE DOWNLOADED: User {current_user.email} downloaded the digital file for book ID: {book_id}.")

    return FileResponse(
        file_path,
        filename=os.path.basename(file_path),
        headers={"Cache-Control": "no-store"}
    )


@router.get("/", response_model=List[BookResponse])
def get_books(
    skip: int = 0,
    limit: int = 100,
    search: Optional[str] = None,
    category_id: Optional[int] = None,
    is_physical: Optional[bool] = None,
    is_digital: Optional[bool] = None,
    db: Session = Depends(get_db)
):
    query = db.query(Book)
    
    if search:
        query = query.filter(
            or_(
                Book.title.ilike(f"%{search}%"),
                Book.author_name.ilike(f"%{search}%")
            )
        )
        
    if category_id is not None:
        query = query.filter(Book.category_id == category_id)
        
    if is_physical is not None:
        query = query.filter(Book.is_physical == is_physical)
        
    if is_digital is not None:
        query = query.filter(Book.is_digital == is_digital)
        
    books = query.offset(skip).limit(limit).all()

    logger.info(f"BOOKS RETRIEVED: List of books accessed (Search: '{search}', Category: {category_id}, Digital: {is_digital}).")
    
    return books


@router.get("/{book_id}", response_model=BookResponse)
def get_single_book(book_id: int, db: Session = Depends(get_db)):
    book = book_repo.get_by_id(db=db, id=book_id)
    if not book:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail="Book not found."
        )

    logger.info(f"BOOK ACCESSED: Details for book ID: {book_id} were viewed.")
    
    return book


@router.post("/{book_id}/buy", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
def buy_book_endpoint(
    book_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Book not found.")
        
    transaction = transaction_repo.buy_book(db=db, user_id=current_user.id, book_id=book_id)

    checkout_session = create_checkout(request, db, book, transaction, book.price, book.title)

    logger.info(f"CHECKOUT INITIATED: User {current_user.email} started the purchase process for book ID: {book_id} (Transaction ID: {transaction.id}).")

    return checkout_reply(transaction, checkout_session)


@router.post("/{book_id}/buy-ebook", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
def buy_ebook_endpoint(
    book_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Book not found.")

    transaction = transaction_repo.buy_ebook(db=db, user_id=current_user.id, book_id=book_id)

    ebook_price = get_ebook_price(book.price)
    checkout_session = create_checkout(request, db, book, transaction, ebook_price, f"{book.title} (e-book)")

    logger.info(f"CHECKOUT INITIATED: User {current_user.email} started buying the e-book of book ID: {book_id} for {ebook_price} RON (Transaction ID: {transaction.id}).")

    return checkout_reply(transaction, checkout_session)


@router.post("/{book_id}/borrow", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
def borrow_book_endpoint(
    book_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    transaction = transaction_repo.borrow_book(db=db, user_id=current_user.id, book_id=book_id)

    logger.info(f"BOOK BORROWED: User {current_user.email} borrowed book ID: {book_id}.")

    return transaction


@router.post("/{book_id}/return", response_model=TransactionResponse, status_code=status.HTTP_200_OK)
def return_book_endpoint(
    book_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    transaction = transaction_repo.return_book(db=db, user_id=current_user.id, book_id=book_id)

    logger.info(f"BOOK RETURNED: User {current_user.email} returned book ID: {book_id}.")

    return transaction