(function () {
  'use strict';

  var btn = document.getElementById('mwPwaInstallBtn');
  var closeBtn = document.getElementById('mwPwaInstallClose');
  var iosTip = document.getElementById('mwPwaIosTip');
  var iosClose = document.getElementById('mwPwaIosClose');
  if (!btn) return;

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

  function showButton() {
    btn.classList.add('is-visible');
    btn.setAttribute('aria-hidden', 'false');
  }

  function hideButtonTemporarily() {
    btn.classList.remove('is-visible');
    btn.setAttribute('aria-hidden', 'true');
    if (iosTip) iosTip.classList.remove('is-open');
  }

  // Toujours visible (même après installation)
  showButton();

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
    showButton();
  });

  btn.addEventListener('click', function (event) {
    if (event.target === closeBtn || (closeBtn && closeBtn.contains(event.target))) {
      return;
    }

    if (isStandalone()) {
      window.alert(
        'App Mwinda est déjà installée sur cet appareil.\n' +
          'Retrouvez l’icône sur votre bureau ou écran d’accueil.'
      );
      return;
    }

    if (deferredPrompt) {
      deferredPrompt.prompt();
      deferredPrompt.userChoice.finally(function () {
        deferredPrompt = null;
        showButton();
      });
      return;
    }

    if (isIos() && iosTip) {
      iosTip.classList.add('is-open');
      return;
    }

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
      // Masque seulement pour cette page ; réapparaît à la prochaine visite
      hideButtonTemporarily();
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
})();
