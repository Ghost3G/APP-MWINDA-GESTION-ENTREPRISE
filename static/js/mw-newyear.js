(() => {
    const overlay = document.getElementById('nyOverlay');
    if (!overlay) return;

    const burst = overlay.querySelector('.ny-burst');
    const closeBtn = overlay.querySelector('[data-ny-close]');
    const colors = ['#fde047', '#facc15', '#ef4444', '#22c55e', '#f8fafc', '#fb923c'];
    let closed = false;

    const spawnParticles = () => {
        if (!burst) return;
        const count = window.matchMedia('(max-width: 720px)').matches ? 28 : 48;
        for (let i = 0; i < count; i += 1) {
            const el = document.createElement('span');
            el.className = 'ny-particle';
            el.style.left = `${Math.random() * 100}%`;
            el.style.background = colors[i % colors.length];
            el.style.setProperty('--nx', `${(Math.random() * 120) - 60}px`);
            el.style.animationDuration = `${2.4 + Math.random() * 2.6}s`;
            el.style.animationDelay = `${Math.random() * 1.4}s`;
            burst.appendChild(el);
        }
    };

    const close = () => {
        if (closed) return;
        closed = true;
        overlay.classList.add('is-leaving');
        window.setTimeout(() => overlay.remove(), 480);
    };

    spawnParticles();
    closeBtn?.addEventListener('click', (e) => {
        e.stopPropagation();
        close();
    });
    overlay.addEventListener('click', close);
    overlay.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' || e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            close();
        }
    });
    window.setTimeout(close, 7800);
    window.requestAnimationFrame(() => overlay.focus());
})();
