document.addEventListener('DOMContentLoaded', () => {
    const booksContainer = document.getElementById('booksContainer');
    const messageBox = document.getElementById('catalogMessage');
    const resultCount = document.getElementById('resultCount');
    const filtersForm = document.getElementById('catalogFilters');
    const searchInput = document.getElementById('searchInput');
    const categorySelect = document.getElementById('categorySelect');
    const formatSelect = document.getElementById('formatSelect');

    const PLACEHOLDER_COVER = '/static/img/no-cover.svg';

    function showGridNote(text) {
        const note = document.createElement('p');
        note.className = 'grid-note';
        note.textContent = text;
        booksContainer.replaceChildren(note);
    }

    function getCoverAddress(book) {
        if (!book.cover_image_url) {
            return PLACEHOLDER_COVER;
        }

        let path = book.cover_image_url.replace(/\\/g, '/');
        if (!path.includes('uploads')) {
            path = 'uploads/covers/' + path;
        }
        return path.startsWith('/') ? path : '/' + path;
    }

    function createBadge(text, className) {
        const badge = document.createElement('span');
        badge.className = `badge ${className}`;
        badge.textContent = text;
        return badge;
    }

    function createBookCard(book) {
        const card = document.createElement('article');
        card.className = 'book-card';

        const coverContainer = document.createElement('div');
        coverContainer.className = 'book-cover-container';

        const cover = document.createElement('img');
        cover.className = 'book-cover';
        cover.src = getCoverAddress(book);
        cover.alt = `Cover of ${book.title}`;
        cover.loading = 'lazy';
        cover.width = 300;
        cover.height = 450;
        cover.addEventListener('error', () => {
            if (!cover.src.endsWith(PLACEHOLDER_COVER)) {
                cover.src = PLACEHOLDER_COVER;
            }
        });
        coverContainer.appendChild(cover);

        const info = document.createElement('div');
        info.className = 'book-info';

        const title = document.createElement('h2');
        title.className = 'book-title';

        const titleLink = document.createElement('a');
        titleLink.href = `/book/${encodeURIComponent(book.id)}`;
        titleLink.textContent = book.title;
        title.appendChild(titleLink);

        const author = document.createElement('p');
        author.className = 'book-author';
        author.textContent = `by ${book.author_name || 'Unknown author'}`;

        const badges = document.createElement('div');
        badges.className = 'book-badges';
        badges.appendChild(
            book.stock > 0
                ? createBadge('In stock', 'badge-in-stock')
                : createBadge('Out of stock', 'badge-out-of-stock')
        );
        if (book.is_digital) {
            badges.appendChild(createBadge('E-book', 'badge-digital'));
        }

        const meta = document.createElement('div');
        meta.className = 'book-meta';

        const price = document.createElement('p');
        price.className = 'book-price';
        price.textContent = `${Number(book.price).toFixed(2)} RON`;
        meta.appendChild(price);

        info.append(title, author, badges, meta);
        card.append(coverContainer, info);
        return card;
    }

    async function loadCategories() {
        try {
            const response = await apiFetch('/categories/');
            if (!response.ok) {
                return;
            }

            const categories = await response.json();
            categories.forEach((category) => {
                const option = document.createElement('option');
                option.value = category.id;
                option.textContent = category.name;
                option.dataset.slug = category.slug;
                categorySelect.appendChild(option);
            });
        } catch (error) {
            console.error('Could not load the categories:', error);
        }
    }

    async function loadBooks() {
        hideMessage(messageBox);

        const params = new URLSearchParams();
        const searchText = searchInput.value.trim();

        if (searchText) {
            params.set('search', searchText);
        }
        if (categorySelect.value) {
            params.set('category_id', categorySelect.value);
        }
        if (formatSelect.value === 'digital') {
            params.set('is_digital', 'true');
        }

        try {
            const response = await apiFetch(`/books/?${params.toString()}`);

            if (!response.ok) {
                showGridNote('');
                resultCount.textContent = '';
                showMessage(messageBox, await readErrorMessage(response, 'Could not load the books.'));
                return;
            }

            const books = await response.json();

            if (books.length === 0) {
                resultCount.textContent = 'No books found';
                showGridNote('No books match your search.');
                return;
            }

            resultCount.textContent = books.length === 1 ? '1 book' : `${books.length} books`;
            booksContainer.replaceChildren(...books.map(createBookCard));
        } catch (error) {
            console.error('Could not load the books:', error);
            showGridNote('');
            resultCount.textContent = '';
            showMessage(messageBox, 'Could not reach the server. Please try again.');
        }
    }

    let searchTimer = null;
    searchInput.addEventListener('input', () => {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(loadBooks, 350);
    });

    function showCategoryInAddress() {
        const option = categorySelect.selectedOptions[0];
        const slug = option ? option.dataset.slug : '';
        const path = slug ? `/catalog/${encodeURIComponent(slug)}` : '/catalog';

        history.replaceState(null, '', path + window.location.search);
        document.title = `${slug ? option.textContent + ' books' : 'Book catalog'} | E-Library & Bookstore`;
    }

    categorySelect.addEventListener('change', () => {
        showCategoryInAddress();
        loadBooks();
    });
    formatSelect.addEventListener('change', loadBooks);
    filtersForm.addEventListener('submit', (event) => {
        event.preventDefault();
        loadBooks();
    });

    async function start() {
        const addressParams = new URLSearchParams(window.location.search);

        searchInput.value = addressParams.get('search') || '';

        await loadCategories();

        categorySelect.value = categorySelect.dataset.selected || '';

        loadBooks();
    }

    start();
});
