(function () {
    'use strict';

    function setupSidebar() {
        const sidebar = document.getElementById('sidebar');
        const backdrop = document.getElementById('sidebarBackdrop');
        const toggle = document.getElementById('menuToggle');
        const close = document.getElementById('sidebarClose');
        if (!sidebar || !backdrop || !toggle) return;

        function openSidebar() {
            sidebar.classList.add('is-open');
            backdrop.classList.add('is-visible');
            document.body.classList.add('sidebar-open');
            toggle.setAttribute('aria-expanded', 'true');
        }

        function closeSidebar() {
            sidebar.classList.remove('is-open');
            backdrop.classList.remove('is-visible');
            document.body.classList.remove('sidebar-open');
            toggle.setAttribute('aria-expanded', 'false');
        }

        toggle.addEventListener('click', function () {
            if (sidebar.classList.contains('is-open')) {
                closeSidebar();
            } else {
                openSidebar();
            }
        });

        if (close) close.addEventListener('click', closeSidebar);
        backdrop.addEventListener('click', closeSidebar);
        document.addEventListener('keydown', function (event) {
            if (event.key === 'Escape') closeSidebar();
        });
        sidebar.querySelectorAll('a').forEach(function (link) {
            link.addEventListener('click', function () {
                if (window.matchMedia('(max-width: 960px)').matches) {
                    closeSidebar();
                }
            });
        });
    }

    function setupAccountFilter() {
        const marketplaceSelect = document.querySelector('[data-marketplace-filter]');
        const accountSelect = document.querySelector('[data-account-select]');
        if (!marketplaceSelect || !accountSelect) return;

        const allOptions = Array.from(accountSelect.options).map(function (option) {
            return {
                value: option.value,
                text: option.textContent,
                marketplace: option.dataset.marketplace || ''
            };
        });

        function applyFilter() {
            const marketplace = marketplaceSelect.value;
            const currentValue = accountSelect.value;
            const filtered = allOptions.filter(function (option) {
                return !option.value || !marketplace || option.marketplace === marketplace;
            });
            accountSelect.innerHTML = '';
            filtered.forEach(function (option) {
                const element = document.createElement('option');
                element.value = option.value;
                element.textContent = option.text;
                if (option.marketplace) element.dataset.marketplace = option.marketplace;
                accountSelect.appendChild(element);
            });
            const stillExists = filtered.some(function (option) {
                return option.value === currentValue;
            });
            accountSelect.value = stillExists ? currentValue : '';
        }

        marketplaceSelect.addEventListener('change', applyFilter);
        applyFilter();
    }

    function setupGalleryLightbox() {
        const lightbox = document.getElementById('lightbox');
        const triggers = Array.from(
            document.querySelectorAll('[data-lightbox-open]')
        );
        if (!lightbox || !triggers.length) return;

        const image = lightbox.querySelector('[data-lightbox-image]');
        const counter = document.getElementById('lightboxCounter');
        const original = document.getElementById('lightboxOriginal');
        const closeButton = lightbox.querySelector('.lightbox__close');
        const prevButton = lightbox.querySelector('[data-lightbox-prev]');
        const nextButton = lightbox.querySelector('[data-lightbox-next]');
        const items = triggers.map(function (trigger) {
            const img = trigger.querySelector('img');
            return (
                trigger.dataset.fullSrc ||
                (img ? img.currentSrc || img.src : '')
            );
        });
        let currentIndex = 0;
        let lastFocused = null;

        function show(index) {
            if (!items.length) return;
            currentIndex = (index + items.length) % items.length;
            const src = items[currentIndex];
            image.src = src;
            image.alt = triggers[currentIndex].getAttribute('aria-label') || image.alt;
            if (counter) {
                counter.textContent =
                    triggers.length > 1
                        ? currentIndex + 1 + ' / ' + items.length
                        : 'Изображение';
            }
            if (original) original.href = src;
        }

        function open(index) {
            lastFocused = document.activeElement;
            show(index);
            lightbox.hidden = false;
            document.body.classList.add('lightbox-open');
            if (closeButton) closeButton.focus();
        }

        function close() {
            lightbox.hidden = true;
            document.body.classList.remove('lightbox-open');
            image.removeAttribute('src');
            if (lastFocused && typeof lastFocused.focus === 'function') {
                lastFocused.focus();
            }
        }

        triggers.forEach(function (trigger, index) {
            trigger.addEventListener('click', function (event) {
                event.preventDefault();
                const datasetIndex = Number(trigger.dataset.index);
                open(
                    Number.isInteger(datasetIndex) && datasetIndex >= 0
                        ? datasetIndex
                        : index
                );
            });
        });

        lightbox.querySelectorAll('[data-lightbox-close]').forEach(function (el) {
            el.addEventListener('click', close);
        });
        if (prevButton) {
            prevButton.addEventListener('click', function () {
                show(currentIndex - 1);
            });
        }
        if (nextButton) {
            nextButton.addEventListener('click', function () {
                show(currentIndex + 1);
            });
        }

        document.addEventListener('keydown', function (event) {
            if (lightbox.hidden) return;
            if (event.key === 'Escape') {
                event.preventDefault();
                close();
            } else if (event.key === 'ArrowLeft') {
                event.preventDefault();
                show(currentIndex - 1);
            } else if (event.key === 'ArrowRight') {
                event.preventDefault();
                show(currentIndex + 1);
            } else if (event.key === 'Tab') {
                const focusable = Array.from(
                    lightbox.querySelectorAll('button, a[href]')
                ).filter(function (el) {
                    return el.offsetParent !== null;
                });
                if (!focusable.length) return;
                const first = focusable[0];
                const last = focusable[focusable.length - 1];
                if (event.shiftKey && document.activeElement === first) {
                    event.preventDefault();
                    last.focus();
                } else if (!event.shiftKey && document.activeElement === last) {
                    event.preventDefault();
                    first.focus();
                }
            }
        });

        let touchStartX = null;
        let touchStartY = null;
        lightbox.addEventListener(
            'touchstart',
            function (event) {
                if (!event.touches || event.touches.length !== 1) return;
                touchStartX = event.touches[0].clientX;
                touchStartY = event.touches[0].clientY;
            },
            { passive: true }
        );
        lightbox.addEventListener(
            'touchend',
            function (event) {
                if (
                    touchStartX === null ||
                    !event.changedTouches ||
                    !event.changedTouches.length ||
                    items.length < 2
                ) {
                    return;
                }
                const deltaX = event.changedTouches[0].clientX - touchStartX;
                const deltaY = event.changedTouches[0].clientY - touchStartY;
                if (Math.abs(deltaX) > 50 && Math.abs(deltaX) > Math.abs(deltaY)) {
                    show(currentIndex + (deltaX < 0 ? 1 : -1));
                }
                touchStartX = null;
                touchStartY = null;
            },
            { passive: true }
        );
    }

    document.addEventListener('DOMContentLoaded', function () {
        setupSidebar();
        setupAccountFilter();
        setupGalleryLightbox();
    });
})();
