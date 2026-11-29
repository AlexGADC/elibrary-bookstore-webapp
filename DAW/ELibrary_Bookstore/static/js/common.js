function getToken() {
    return localStorage.getItem('token');
}

function setToken(token) {
    localStorage.setItem('token', token);
}

function clearToken() {
    localStorage.removeItem('token');
}

function isLoggedIn() {
    return Boolean(getToken());
}

function getCsrfToken() {
    const match = document.cookie.match(/(?:^|; )csrf_token=([^;]*)/);
    return match ? decodeURIComponent(match[1]) : '';
}

function apiFetch(url, options = {}) {
    const method = (options.method || 'GET').toUpperCase();
    const headers = { ...(options.headers || {}) };

    if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
        headers['X-CSRF-Token'] = getCsrfToken();
    }

    const token = getToken();
    if (token && !headers['Authorization']) {
        headers['Authorization'] = `Bearer ${token}`;
    }

    return fetch(url, { ...options, headers });
}

async function readErrorMessage(response, fallback = 'Something went wrong. Please try again.') {
    try {
        const data = await response.json();

        if (typeof data.detail === 'string') {
            return data.detail;
        }

        if (Array.isArray(data.detail)) {
            return data.detail
                .map((problem) => {
                    const field = problem.loc ? problem.loc[problem.loc.length - 1] : '';
                    return field ? `${field}: ${problem.msg}` : problem.msg;
                })
                .join(' ');
        }
    } catch (error) {
    }

    return fallback;
}

function showMessage(element, text, type = 'error') {
    if (!element) {
        return;
    }

    element.textContent = text;
    element.className = `alert alert-${type}`;
    element.hidden = false;
}

function hideMessage(element) {
    if (element) {
        element.hidden = true;
    }
}

function applyAuthState() {
    const loggedIn = isLoggedIn();

    document.querySelectorAll('[data-auth="guest"]').forEach((element) => {
        element.hidden = loggedIn;
    });

    document.querySelectorAll('[data-auth="user"]').forEach((element) => {
        element.hidden = !loggedIn;
    });
}

document.addEventListener('DOMContentLoaded', () => {
    applyAuthState();

    document.querySelectorAll('.site-nav .nav-link').forEach((link) => {
        if (link.getAttribute('href') === window.location.pathname) {
            link.classList.add('is-current');
            link.setAttribute('aria-current', 'page');
        }
    });

    const logoutButton = document.getElementById('logoutBtn');
    if (logoutButton) {
        logoutButton.addEventListener('click', () => {
            clearToken();
            window.location.href = '/catalog';
        });
    }

    const navToggle = document.getElementById('navToggle');
    const siteNav = document.getElementById('siteNav');

    if (navToggle && siteNav) {
        navToggle.addEventListener('click', () => {
            const isOpen = siteNav.classList.toggle('is-open');
            navToggle.setAttribute('aria-expanded', String(isOpen));
        });
    }
});
