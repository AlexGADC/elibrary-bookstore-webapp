document.addEventListener('DOMContentLoaded', () => {
    const LOGIN_ADDRESS = '/login?next=/admin';

    const messageBox = document.getElementById('adminMessage');
    const content = document.getElementById('adminContent');

    if (!isLoggedIn()) {
        window.location.href = LOGIN_ADDRESS;
        return;
    }

    if (!isAdmin()) {
        showMessage(messageBox, 'This page is only for administrators. If you are one, please log out and log in again.');
        return;
    }

    content.hidden = false;

    const bookFormPanel = document.getElementById('bookFormPanel');
    const bookFormTitle = document.getElementById('bookFormTitle');
    const bookForm = document.getElementById('bookForm');
    const bookSaveButton = document.getElementById('bookSaveBtn');
    const addBookButton = document.getElementById('addBookBtn');
    const booksTableBody = document.getElementById('booksTableBody');

    const titleInput = document.getElementById('bookTitle');
    const authorInput = document.getElementById('bookAuthor');
    const categorySelect = document.getElementById('bookCategory');
    const priceInput = document.getElementById('bookPrice');
    const stockInput = document.getElementById('bookStock');
    const descriptionInput = document.getElementById('bookDescription');
    const coverInput = document.getElementById('bookCover');
    const fileInput = document.getElementById('bookFile');
    const coverHint = document.getElementById('bookCoverHint');
    const fileHint = document.getElementById('bookFileHint');

    const categoryForm = document.getElementById('categoryForm');
    const categoryNameInput = document.getElementById('categoryName');
    const categorySlugInput = document.getElementById('categorySlug');
    const categorySaveButton = document.getElementById('categorySaveBtn');
    const categoriesTableBody = document.getElementById('categoriesTableBody');

    const COVER_HINT = 'Optional. Up to 12 MB.';
    const FILE_HINT = 'Optional. PDF or EPUB, up to 12 MB.';

    let books = [];
    let categories = [];
    let editingBookId = null;
    let slugTypedByHand = false;

    function notify(text, type = 'error') {
        showMessage(messageBox, text, type);
        messageBox.scrollIntoView({ block: 'center' });
    }

    async function showProblem(response, fallback) {
        if (response.status === 401) {
            clearToken();
            window.location.href = LOGIN_ADDRESS;
            return;
        }
        notify(await readErrorMessage(response, fallback));
    }

    function createCell(text) {
        const cell = document.createElement('td');
        cell.textContent = text;
        return cell;
    }

    function createNoteRow(text, columns) {
        const row = document.createElement('tr');
        const cell = createCell(text);
        cell.colSpan = columns;
        cell.className = 'muted';
        row.appendChild(cell);
        return row;
    }

    function createActionButton(text, className, action) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = `btn btn-small ${className}`;
        button.textContent = text;
        button.addEventListener('click', action);
        return button;
    }

    function getCategoryName(categoryId) {
        const category = categories.find((item) => item.id === categoryId);
        return category ? category.name : 'No category';
    }

    function createBookRow(book) {
        const row = document.createElement('tr');

        const coverCell = document.createElement('td');
        const cover = document.createElement('img');
        cover.className = 'table-cover';
        cover.src = getCoverAddress(book.cover_image_url);
        cover.alt = '';
        cover.loading = 'lazy';
        cover.width = 40;
        cover.height = 60;
        coverCell.appendChild(cover);

        const bookCell = document.createElement('td');
        const titleLink = document.createElement('a');
        titleLink.href = `/book/${encodeURIComponent(book.id)}`;
        titleLink.textContent = book.title;
        const author = document.createElement('div');
        author.className = 'muted';
        author.textContent = book.author_name;
        bookCell.append(titleLink, author);

        const actionsCell = document.createElement('td');
        const actions = document.createElement('div');
        actions.className = 'table-actions';
        actions.append(
            createActionButton('Edit', 'btn-outline', () => openBookForm(book)),
            createActionButton('Delete', 'btn-danger', () => deleteBook(book))
        );
        actionsCell.appendChild(actions);

        row.append(
            coverCell,
            bookCell,
            createCell(getCategoryName(book.category_id)),
            createCell(`${Number(book.price).toFixed(2)} RON`),
            createCell(String(book.stock)),
            createCell(book.digital_file_url ? 'Yes' : 'No'),
            actionsCell
        );
        return row;
    }

    function createCategoryRow(category) {
        const row = document.createElement('tr');
        const bookCount = books.filter((book) => book.category_id === category.id).length;

        const actionsCell = document.createElement('td');
        actionsCell.appendChild(createActionButton('Delete', 'btn-danger', () => deleteCategory(category)));

        row.append(
            createCell(category.name),
            createCell(category.slug),
            createCell(String(bookCount)),
            actionsCell
        );
        return row;
    }

    function showTables() {
        booksTableBody.replaceChildren(
            ...(books.length ? books.map(createBookRow) : [createNoteRow('There are no books yet.', 7)])
        );
        categoriesTableBody.replaceChildren(
            ...(categories.length ? categories.map(createCategoryRow) : [createNoteRow('There are no categories yet.', 4)])
        );

        const chosenCategory = categorySelect.value;
        const firstOption = categorySelect.options[0];
        categorySelect.replaceChildren(firstOption, ...categories.map((category) => {
            const option = document.createElement('option');
            option.value = category.id;
            option.textContent = category.name;
            return option;
        }));
        categorySelect.value = chosenCategory;
    }

    async function loadData() {
        const [booksResponse, categoriesResponse] = await Promise.all([
            apiFetch('/books/?limit=1000'),
            apiFetch('/categories/')
        ]);

        if (!booksResponse.ok || !categoriesResponse.ok) {
            notify('Could not load the books and categories.');
            return;
        }

        books = await booksResponse.json();
        categories = await categoriesResponse.json();
        books.sort((first, second) => first.title.localeCompare(second.title));
        showTables();
    }

    function openBookForm(book) {
        editingBookId = book ? book.id : null;
        bookForm.reset();

        bookFormTitle.textContent = book ? `Edit "${book.title}"` : 'Add a book';
        coverHint.textContent = book && book.cover_image_url ? 'This book has a cover. Choose a file only to replace it.' : COVER_HINT;
        fileHint.textContent = book && book.digital_file_url ? 'This book has an e-book file. Choose a file only to replace it.' : FILE_HINT;

        if (book) {
            titleInput.value = book.title;
            authorInput.value = book.author_name;
            categorySelect.value = book.category_id === null ? '' : String(book.category_id);
            priceInput.value = Number(book.price).toFixed(2);
            stockInput.value = String(book.stock);
            descriptionInput.value = book.description || '';
        }

        hideMessage(messageBox);
        bookFormPanel.hidden = false;
        bookFormPanel.scrollIntoView({ block: 'start' });
        titleInput.focus();
    }

    function closeBookForm() {
        editingBookId = null;
        bookForm.reset();
        bookFormPanel.hidden = true;
    }

    async function uploadFile(address, file) {
        const formData = new FormData();
        formData.append('file', file);

        const response = await apiFetch(address, { method: 'POST', body: formData });
        return response.ok ? '' : await readErrorMessage(response, 'The file could not be uploaded.');
    }

    async function saveBook() {
        const bookData = {
            title: titleInput.value.trim(),
            author_name: authorInput.value.trim(),
            description: descriptionInput.value.trim() || null,
            price: Number(priceInput.value),
            stock: Number(stockInput.value),
            category_id: Number(categorySelect.value)
        };

        const response = await apiFetch(editingBookId ? `/books/${editingBookId}` : '/books/', {
            method: editingBookId ? 'PATCH' : 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(bookData)
        });

        if (!response.ok) {
            await showProblem(response, 'Could not save the book.');
            return;
        }

        const savedBook = await response.json();
        const bookId = editingBookId || savedBook.id;
        const problems = [];

        if (coverInput.files[0]) {
            const problem = await uploadFile(`/books/${bookId}/upload-cover`, coverInput.files[0]);
            if (problem) {
                problems.push(`Cover: ${problem}`);
            }
        }

        if (fileInput.files[0]) {
            const problem = await uploadFile(`/books/${bookId}/upload-file`, fileInput.files[0]);
            if (problem) {
                problems.push(`E-book file: ${problem}`);
            }
        }

        closeBookForm();
        await loadData();

        if (problems.length) {
            notify(`"${bookData.title}" was saved, but a file was not. ${problems.join(' ')}`);
        } else {
            notify(`"${bookData.title}" was saved.`, 'success');
        }
    }

    async function deleteBook(book) {
        const question = `Delete "${book.title}"?\n\nIts cover, its e-book file and the records of its loans and purchases are deleted too. This cannot be undone.`;
        if (!window.confirm(question)) {
            return;
        }

        try {
            const response = await apiFetch(`/books/${book.id}`, { method: 'DELETE' });

            if (!response.ok) {
                await showProblem(response, 'Could not delete the book.');
                return;
            }

            if (editingBookId === book.id) {
                closeBookForm();
            }
            await loadData();
            notify(`"${book.title}" was deleted.`, 'success');
        } catch (error) {
            console.error(error);
            notify('Could not reach the server. Please try again.');
        }
    }

    function makeSlug(text) {
        return text
            .toLowerCase()
            .normalize('NFD')
            .replace(/[̀-ͯ]/g, '')
            .replace(/[^a-z0-9]+/g, '-')
            .replace(/^-+|-+$/g, '');
    }

    async function saveCategory() {
        const categoryData = {
            name: categoryNameInput.value.trim(),
            slug: categorySlugInput.value.trim()
        };

        const response = await apiFetch('/categories/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(categoryData)
        });

        if (!response.ok) {
            await showProblem(response, 'Could not add the category.');
            return;
        }

        categoryForm.reset();
        slugTypedByHand = false;
        await loadData();
        notify(`The category "${categoryData.name}" was added.`, 'success');
    }

    async function deleteCategory(category) {
        if (!window.confirm(`Delete the category "${category.name}"?`)) {
            return;
        }

        try {
            const response = await apiFetch(`/categories/${category.id}`, { method: 'DELETE' });

            if (!response.ok) {
                await showProblem(response, 'Could not delete the category.');
                return;
            }

            await loadData();
            notify(`The category "${category.name}" was deleted.`, 'success');
        } catch (error) {
            console.error(error);
            notify('Could not reach the server. Please try again.');
        }
    }

    async function runForm(button, busyText, action) {
        const normalText = button.textContent;
        button.disabled = true;
        button.textContent = busyText;

        try {
            await action();
        } catch (error) {
            console.error(error);
            notify('Could not reach the server. Please try again.');
        }

        button.disabled = false;
        button.textContent = normalText;
    }

    addBookButton.addEventListener('click', () => openBookForm(null));
    document.getElementById('bookCancelBtn').addEventListener('click', closeBookForm);

    bookForm.addEventListener('submit', (event) => {
        event.preventDefault();
        runForm(bookSaveButton, 'Saving...', saveBook);
    });

    categoryNameInput.addEventListener('input', () => {
        if (!slugTypedByHand) {
            categorySlugInput.value = makeSlug(categoryNameInput.value);
        }
    });

    categorySlugInput.addEventListener('input', () => {
        slugTypedByHand = categorySlugInput.value !== '';
    });

    categoryForm.addEventListener('submit', (event) => {
        event.preventDefault();
        runForm(categorySaveButton, 'Adding...', saveCategory);
    });

    loadData().catch((error) => {
        console.error('Could not load the admin page:', error);
        notify('Could not reach the server. Please try again.');
    });
});
