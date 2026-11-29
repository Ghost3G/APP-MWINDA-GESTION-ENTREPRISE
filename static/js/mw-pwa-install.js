(function () {
  'use strict';

  var btn = document.getElementById('mwPwaInstallBtn');
  var closeBtn = document.getElementById('mwPwaInstallClose');
  var iosTip = document.getElementById('mwPwaIosTip');
  var iosClose = document.getElementById('mwPwaIosClose');
  var notSafariBox = document.getElementById('mwPwaNotSafari');
  var copyBtn = document.getElementById('mwPwaCopyLink');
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

  function isAndroid() {
    return /Android/i.test(window.navigator.userAgent || '');
  }

  function isSafari() {
    var ua = window.navigator.userAgent || '';
    // Chrome/Firefox/Edge/Google App on iOS include CriOS/FxiOS/EdgiOS; vrai Safari non
    var isWebkit = /Safari/i.test(ua);
    var isOther = /CriOS|FxiOS|EdgiOS|OPiOS|GSA|Chrome|Firefox|Edg/i.test(ua);
    return isIos() && isWebkit && !isOther;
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

  function openIosGuide() {
    if (!iosTip) return;
    if (notSafariBox) {
      if (isSafari()) {
        notSafariBox.setAttribute('hidden', '');
      } else {
        notSafariBox.removeAttribute('hidden');
      }
    }
    iosTip.classList.add('is-open');
    iosTip.setAttribute('aria-hidden', 'false');
  }

  // Toujours visible (même après installation)
  showButton();

  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js').catch(function () {
        /* silencieux */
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

    // Android / Chrome desktop : installation native en 1 clic si dispo
    if (deferredPrompt) {
      deferredPrompt.prompt();
      deferredPrompt.userChoice.finally(function () {
        deferredPrompt = null;
        showButton();
      });
      return;
    }

    // iPhone / iPad : Apple bloque l’install auto → guide Safari
    if (isIos()) {
      openIosGuide();
      return;
    }

    if (isAndroid()) {
      window.alert(
        'Pour installer App Mwinda sur Android :\n' +
          '1. Menu ⋮ du navigateur\n' +
          '2. « Installer l’application » ou « Ajouter à l’écran d’accueil »\n\n' +
          'Astuce : utilisez Chrome pour une installation plus simple.'
      );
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
      hideButtonTemporarily();
    });
  }

  if (copyBtn) {
    copyBtn.addEventListener('click', function () {
      var url = window.location.origin + '/';
      function done() {
        copyBtn.textContent = 'Lien copié ✓';
        setTimeout(function () {
          copyBtn.textContent = 'Copier le lien';
        }, 1800);
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(url).then(done).catch(function () {
          window.prompt('Copiez ce lien, puis ouvrez-le dans Safari :', url);
        });
      } else {
        window.prompt('Copiez ce lien, puis ouvrez-le dans Safari :', url);
      }
    });
  }

  if (iosClose && iosTip) {
    iosClose.addEventListener('click', function () {
      iosTip.classList.remove('is-open');
      iosTip.setAttribute('aria-hidden', 'true');
    });
    iosTip.addEventListener('click', function (event) {
      if (event.target === iosTip) {
        iosTip.classList.remove('is-open');
        iosTip.setAttribute('aria-hidden', 'true');
      }
    });
  }
})();
