document.addEventListener('DOMContentLoaded', () => {
    const LOGIN_ADDRESS = '/login?next=/my-books';

    if (!isLoggedIn()) {
        window.location.href = LOGIN_ADDRESS;
        return;
    }

    const messageBox = document.getElementById('myBooksMessage');
    const note = document.getElementById('myBooksNote');

    const groups = [
        {
            panel: document.getElementById('loansPanel'),
            list: document.getElementById('loansList'),
            matches: (item) => item.type === 'loan' && item.status === 'active',
            createRow: createLoanRow
        },
        {
            panel: document.getElementById('ebooksPanel'),
            list: document.getElementById('ebooksList'),
            matches: (item) => item.type === 'buy_ebook' && item.status === 'completed',
            createRow: createEbookRow
        },
        {
            panel: document.getElementById('purchasesPanel'),
            list: document.getElementById('purchasesList'),
            matches: (item) => item.type === 'buy' && item.status === 'completed',
            createRow: (item) => createRow(item, `Bought on ${formatDate(item.borrowed_at)}`)
        },
        {
            panel: document.getElementById('returnedPanel'),
            list: document.getElementById('returnedList'),
            matches: (item) => item.type === 'loan' && item.status === 'returned',
            createRow: (item) => createRow(item, `Borrowed on ${formatDate(item.borrowed_at)}`)
        }
    ];

    function handleExpiredLogin() {
        clearToken();
        window.location.href = LOGIN_ADDRESS;
    }

    function createRow(item, infoText, actionButton) {
        const row = document.createElement('li');
        row.className = 'item-row';

        const cover = document.createElement('img');
        cover.className = 'item-cover';
        cover.src = getCoverAddress(item.cover_image_url);
        cover.alt = `Cover of ${item.book_title}`;
        cover.loading = 'lazy';
        cover.width = 60;
        cover.height = 90;

        const text = document.createElement('div');
        text.className = 'item-text';

        const title = document.createElement('h3');
        title.className = 'item-title';

        const titleLink = document.createElement('a');
        titleLink.href = `/book/${encodeURIComponent(item.book_id)}`;
        titleLink.textContent = item.book_title;
        title.appendChild(titleLink);

        const author = document.createElement('p');
        author.className = 'book-author';
        author.textContent = `by ${item.book_author}`;

        const info = document.createElement('p');
        info.className = 'item-info';
        info.textContent = infoText;

        text.append(title, author, info);
        row.append(cover, text);

        if (actionButton) {
            const action = document.createElement('div');
            action.className = 'item-action';
            action.appendChild(actionButton);
            row.appendChild(action);
        }

        return row;
    }

    function createButton(text, className, busyText, action) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = `btn btn-small ${className}`;
        button.textContent = text;

        button.addEventListener('click', async () => {
            button.disabled = true;
            button.textContent = busyText;
            hideMessage(messageBox);

            try {
                await action();
            } catch (error) {
                console.error(error);
                showMessage(messageBox, 'Could not reach the server. Please try again.');
            }

            button.disabled = false;
            button.textContent = text;
        });

        return button;
    }

    function createLoanRow(item) {
        const isLate = item.due_date && new Date(item.due_date) < new Date();
        const infoText = item.due_date
            ? `${isLate ? 'Late! It was due on' : 'Please return it by'} ${formatDate(item.due_date)}`
            : 'Borrowed';

        const returnButton = createButton('Return', 'btn-outline', 'Returning...', async () => {
            const response = await apiFetch(`/books/${encodeURIComponent(item.book_id)}/return`, { method: 'POST' });

            if (response.status === 401) {
                handleExpiredLogin();
                return;
            }

            if (!response.ok) {
                showMessage(messageBox, await readErrorMessage(response, 'Could not return the book.'));
                return;
            }

            await loadMyBooks();
            showMessage(messageBox, `Thank you! "${item.book_title}" was returned.`, 'success');
        });

        const row = createRow(item, infoText, returnButton);
        if (isLate) {
            row.classList.add('is-late');
        }
        return row;
    }

    function createEbookRow(item) {
        if (!item.has_digital_file) {
            return createRow(item, 'The file is not available right now.');
        }

        const downloadButton = createButton('Download', 'btn-success', 'Preparing the file...', async () => {
            const response = await downloadEbook(item.book_id, item.book_title);

            if (response.status === 401) {
                handleExpiredLogin();
                return;
            }

            if (!response.ok) {
                showMessage(messageBox, await readErrorMessage(response, 'Could not download the file.'));
                return;
            }

            showMessage(messageBox, 'Your download has started.', 'success');
        });

        return createRow(item, `Bought on ${formatDate(item.borrowed_at)}`, downloadButton);
    }

    function showEmptyNote() {
        const catalogLink = document.createElement('a');
        catalogLink.href = '/catalog';
        catalogLink.textContent = 'Browse the catalog';

        note.replaceChildren('You have no books yet. ', catalogLink, ' to borrow or buy one.');
        note.hidden = false;
    }

    async function loadMyBooks() {
        const response = await apiFetch('/books/my-transactions');

        if (response.status === 401) {
            handleExpiredLogin();
            return;
        }

        if (!response.ok) {
            note.hidden = true;
            showMessage(messageBox, await readErrorMessage(response, 'Could not load your books.'));
            return;
        }

        const items = await response.json();
        let shownItems = 0;

        groups.forEach((group) => {
            const groupItems = items.filter(group.matches);
            group.list.replaceChildren(...groupItems.map(group.createRow));
            group.panel.hidden = groupItems.length === 0;
            shownItems += groupItems.length;
        });

        if (shownItems === 0) {
            showEmptyNote();
        } else {
            note.hidden = true;
        }
    }

    loadMyBooks().catch((error) => {
        console.error('Could not load your books:', error);
        note.hidden = true;
        showMessage(messageBox, 'Could not reach the server. Please try again.');
    });
});
