(function () {
  'use strict';

  var btn = document.getElementById('mwPwaInstallBtn');
  var closeBtn = document.getElementById('mwPwaInstallClose');
  var iosTip = document.getElementById('mwPwaIosTip');
  var iosClose = document.getElementById('mwPwaIosClose');
  if (!btn) return;

  var DISMISS_KEY = 'mwinda_pwa_install_dismissed_v1';
  var deferredPrompt = null;

  function isStandalone() {
    return (
      window.matchMedia('(display-mode: standalone)').matches ||
      window.navigator.standalone === true
    );
  }

  function isIos() {
    var ua = window.navigator.userAgent || '';
    return /iPad|iPhone|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  }

  function isDismissed() {
    try {
      return localStorage.getItem(DISMISS_KEY) === '1';
    } catch (err) {
      return false;
    }
  }

  function showButton() {
    if (isStandalone() || isDismissed()) return;
    btn.classList.add('is-visible');
    btn.setAttribute('aria-hidden', 'false');
  }

  function hideButton() {
    btn.classList.remove('is-visible');
    btn.setAttribute('aria-hidden', 'true');
  }

  function dismiss() {
    try {
      localStorage.setItem(DISMISS_KEY, '1');
    } catch (err) {
      /* ignore */
    }
    hideButton();
    if (iosTip) iosTip.classList.remove('is-open');
  }

  // Enregistrement du service worker (critère d'installabilité)
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js').catch(function () {
        /* silencieux : l'app reste utilisable */
      });
    });
  }

  window.addEventListener('beforeinstallprompt', function (event) {
    event.preventDefault();
    deferredPrompt = event;
    showButton();
  });

  window.addEventListener('appinstalled', function () {
    deferredPrompt = null;
    hideButton();
  });

  // iOS / navigateurs sans beforeinstallprompt : proposer le guide
  if (!isStandalone() && !isDismissed() && isIos()) {
    showButton();
  }

  btn.addEventListener('click', function (event) {
    if (event.target === closeBtn || (closeBtn && closeBtn.contains(event.target))) {
      return;
    }

    if (deferredPrompt) {
      deferredPrompt.prompt();
      deferredPrompt.userChoice.finally(function () {
        deferredPrompt = null;
      });
      return;
    }

    if (isIos() && iosTip) {
      iosTip.classList.add('is-open');
      return;
    }

    // Autres cas : tenter d'ouvrir le menu navigateur via info
    window.alert(
      'Pour installer App Mwinda :\n' +
        '• Chrome / Edge : menu ⋮ → « Installer l’application »\n' +
        '• Safari iPhone : Partager → « Sur l’écran d’accueil »'
    );
  });

  if (closeBtn) {
    closeBtn.addEventListener('click', function (event) {
      event.preventDefault();
      event.stopPropagation();
      dismiss();
    });
  }

  if (iosClose && iosTip) {
    iosClose.addEventListener('click', function () {
      iosTip.classList.remove('is-open');
    });
    iosTip.addEventListener('click', function (event) {
      if (event.target === iosTip) iosTip.classList.remove('is-open');
    });
  }

  if (isStandalone()) {
    hideButton();
  }
})();
