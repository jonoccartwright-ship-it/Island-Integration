/* Island Integration — shared behaviour (no dependencies).
   Everything here is progressive enhancement: the site is fully usable
   and readable if this file fails to load. */
(function () {
  'use strict';

  var doc = document;

  /* ---- Clickjacking defence: GitHub Pages cannot send X-Frame-Options or
     frame-ancestors, so if another site frames this one, hide it and break out. */
  if (window.top !== window.self) {
    doc.documentElement.style.display = 'none';
    try { window.top.location = window.self.location; } catch (e) { /* cross-origin: stay hidden */ }
  }
  var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ---- Main navigation and Services disclosure ------------------------- */
  var toggle = doc.querySelector('.nav-toggle');
  var nav = doc.getElementById('site-nav');
  var subToggle = nav && nav.querySelector('.nav__sub-toggle');
  var subItem = subToggle && subToggle.closest('.nav__item');
  if (toggle && nav && subItem) {
    var panel = doc.getElementById(subToggle.getAttribute('aria-controls'));
    var desktop = window.matchMedia('(min-width: 56.3em)');
    var setSub = function (open) {
      subToggle.setAttribute('aria-expanded', String(open));
      subToggle.setAttribute('aria-label', open ? 'Hide services menu' : 'Show services menu');
      subItem.classList.toggle('is-open', open);
      if (open) panel.scrollTop = 0;
    };
    var setNav = function (open) {
      if (!open) setSub(false);
      toggle.setAttribute('aria-expanded', String(open));
      toggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
      nav.classList.toggle('is-open', open);
      if (open) nav.scrollTop = 0;
    };
    toggle.addEventListener('click', function () {
      setNav(!nav.classList.contains('is-open'));
    });
    subToggle.addEventListener('click', function () {
      setSub(!subItem.classList.contains('is-open'));
    });
    subItem.querySelector('.nav__link').addEventListener('pointerenter', function (e) {
      if (desktop.matches && e.pointerType === 'mouse' && !subItem.classList.contains('is-open')) setSub(true);
    });
    subItem.addEventListener('pointerleave', function (e) {
      if (desktop.matches && e.pointerType === 'mouse' && !subItem.contains(doc.activeElement)) setSub(false);
    });
    doc.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape') return;
      if (subItem.classList.contains('is-open')) {
        setSub(false);
        subToggle.focus();
      } else if (nav.classList.contains('is-open')) {
        setNav(false);
        toggle.focus();
      }
    });
    var dismiss = function (e) {
      if (toggle.contains(e.target)) return;
      if (!nav.contains(e.target) || (e.type === 'click' && e.target.closest('a'))) setNav(false);
      else if (!subItem.contains(e.target)) setSub(false);
    };
    doc.addEventListener('click', dismiss);
    doc.addEventListener('focusin', dismiss);
    var resetNav = function () { setNav(false); };
    if (desktop.addEventListener) desktop.addEventListener('change', resetNav);
    else desktop.addListener(resetNav);
    subItem.classList.add('has-disclosure');
  }
  doc.documentElement.classList.add('js');

  /* ---- Header border once the page scrolls ----------------------------- */
  var header = doc.querySelector('.site-header');
  if (header) {
    var stick = function () { header.classList.toggle('is-stuck', (window.scrollY || 0) > 8); };
    window.addEventListener('scroll', stick, { passive: true });
    stick();
  }

  /* ---- Reveal on scroll (once; never hides content if IO is missing) --- */
  var revealEls = doc.querySelectorAll('.reveal');
  if (revealEls.length) {
    if (!('IntersectionObserver' in window) || reduceMotion) {
      revealEls.forEach(function (el) { el.classList.add('is-in'); });
    } else {
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) { entry.target.classList.add('is-in'); io.unobserve(entry.target); }
        });
      }, { rootMargin: '0px 0px -8% 0px', threshold: 0.08 });
      revealEls.forEach(function (el) { io.observe(el); });
    }
  }

  /* Preserve the installation photo until the visitor chooses the film. */
  var video = doc.querySelector('video[data-hero-video]');
  var filmButton = doc.querySelector('.hero__pause');
  if (video && filmButton) {
    var filmSize = window.matchMedia('(min-width: 48em)');
    var filmLabel = filmButton.querySelector('span');
    function syncFilmSize() {
      filmButton.hidden = !filmSize.matches;
      if (!filmSize.matches && !video.paused) video.pause();
    }
    syncFilmSize();
    if (filmSize.addEventListener) filmSize.addEventListener('change', syncFilmSize);
    function showPoster() {
      video.classList.remove('is-ready');
      filmLabel.textContent = 'Play video';
    }
    video.addEventListener('playing', function () {
      video.classList.add('is-ready');
      filmLabel.textContent = 'Pause video';
    });
    video.addEventListener('pause', showPoster);
    video.addEventListener('error', function () { showPoster(); filmButton.hidden = true; });
    filmButton.addEventListener('click', function () {
      if (!video.paused) { video.pause(); return; }
      if (!video.querySelector('source')) {
        ['webm', 'mp4'].forEach(function (type) {
          var source = doc.createElement('source');
          source.src = video.getAttribute('data-' + type);
          source.type = 'video/' + type;
          video.appendChild(source);
        });
        video.muted = true;
        video.load();
      }
      var start = video.play();
      if (start && start.catch) start.catch(function () {
        if (video.paused) showPoster();
        if (video.networkState === 3) filmButton.hidden = true;
      });
    });
  }

  /* ---- Email links: assembled here so the address is not in the page text
     for simple scrapers. Without JS the visitor sees a spelled-out address. */
  doc.querySelectorAll('a[data-mail-u]').forEach(function (a) {
    var addr = a.getAttribute('data-mail-u') + '@' + a.getAttribute('data-mail-d');
    var subj = a.getAttribute('data-mail-subject');
    a.setAttribute('href', 'mailto:' + addr + (subj ? '?subject=' + encodeURIComponent(subj) : ''));
    if (!a.hasAttribute('data-mail-keep')) a.textContent = addr;
  });

  /* ---- Consultation requests ----------------------------------------- */
  var form = doc.querySelector('form[data-consultation]');
  if (form && window.fetch && window.FormData && window.AbortController &&
      window.URLSearchParams && Object.fromEntries && FormData.prototype.entries) {
    var status = form.querySelector('.form__status');
    var button = form.querySelector('button[type="submit"]');
    var choice = form.elements.interest;
    var buttonText = button.textContent;
    var setService = function () {
      var requested = new URLSearchParams(location.search).get('service');
      var option = requested && Array.from(choice.options).find(function (o) {
        return o.dataset.service === requested;
      });
      if (option) choice.value = option.value;
    };
    setService();

    var recovery = form.querySelector('.form__recovery');
    var copy = recovery.querySelector('[data-copy-request]');
    var manual = recovery.querySelector('textarea');
    var hint = recovery.querySelector('.form__hint');
    // Only the public site can send real enquiries. Local previews keep using the stub.
    var production = location.origin === 'https://www.island-integration.com' ||
      location.origin === 'https://island-integration.com';
    var forward = production && form.dataset.consultation === 'formsubmit';
    var destination = forward ? 'https://formsubmit.co/ajax/info@island-integration.com' : form.action;
    // The host can add a second CSP that is stricter than the page's meta tag.
    // Check the known restrictive header before offering to send any form data.
    function blocksForwarding(headers) {
      var policy = headers.get('Content-Security-Policy') || '';
      return policy.split(',').some(function (part) {
        return /(?:^|;)\s*connect-src\s+'self'(?:\s+https:\/\/cloudflareinsights\.com)?\s*(?:;|$)/i.test(part);
      });
    }
    if (production) {
      button.disabled = true;
      button.textContent = 'Checking availability…';
      (async function () {
        var probe = new AbortController();
        var limit = setTimeout(function () { probe.abort(); }, 5000);
        try {
          var reply = await fetch(forward ? location.pathname : form.action, {
            method: forward ? 'HEAD' : 'GET',
            headers: { Accept: forward ? 'text/html' : 'application/json' },
            cache: 'no-store', credentials: 'omit', mode: 'same-origin',
            redirect: 'error', referrerPolicy: 'no-referrer', signal: probe.signal
          });
          var ready = reply.status === 200 &&
            (forward ? !blocksForwarding(reply.headers) : (await reply.json()).ready === true);
          if (ready) {
            if (forward) form.querySelector('[data-delivery-note]').hidden = false;
            button.textContent = buttonText;
            button.disabled = false;
            return;
          }
        } catch (err) {
          // Keep the local copy and email option when offline or unavailable.
        } finally {
          clearTimeout(limit);
        }
        button.parentElement.remove();
        status.textContent = 'Email us directly or fill in the details below and copy your request into an email. Nothing is sent automatically.';
        form.prepend(status);
        status.hidden = recovery.hidden = false;
        copy.classList.replace('btn--ghost', 'btn--primary');
      })();
    }
    var previousBody = '';
    var retryId;
    var values = function () { return Object.fromEntries(new FormData(form)); };
    var showResult = function (message, ok) {
      status.textContent = message;
      status.classList.toggle('form__status--error', !ok);
      status.hidden = false;
      status.focus({preventScroll:true});
      (recovery.hidden ? status : recovery).scrollIntoView({block:'nearest', behavior:'instant'});
    };

    function requestSummary() {
      var data = values();
      return [
        'Consultation request', 'Name: ' + data.name, 'Email: ' + data.email,
        data.phone && 'Phone: ' + data.phone, data.interest && 'Service: ' + data.interest,
        data.message && '\nProject details\n' + data.message
      ].filter(Boolean).join('\n');
    }

    function clearCopy() {
      manual.value = '';
      manual.hidden = hint.hidden = true;
    }

    copy.addEventListener('click', async function () {
      clearCopy();
      var summary = requestSummary();
      try {
        await navigator.clipboard.writeText(summary);
        hint.textContent = 'Copied. Paste your request into an email to us.';
      } catch (err) {
        hint.textContent = 'Copy the selected text, then paste it into an email to us.';
        manual.value = summary;
        manual.hidden = false;
        manual.focus();
        manual.select();
      }
      hint.hidden = false;
      recovery.scrollIntoView({block:'nearest', behavior:'instant'});
    });

    var nameField = form.elements.namedItem('name');
    var emailField = form.elements.email;
    form.addEventListener('input', function (e) {
      if (e.target === nameField || e.target === emailField) e.target.setCustomValidity('');
      clearCopy();
      if (recovery.hidden && !button.disabled) status.hidden = true;
    });
    form.addEventListener('submit', async function (e) {
      e.preventDefault();
      if (button.disabled) return;
      nameField.setCustomValidity(nameField.value.trim() ? '' : 'Please enter your name.');
      var local = emailField.value.split('@')[0];
      emailField.setCustomValidity(local.length > 64 || /(^\.|\.\.|\.$)/.test(local)
        ? 'Please check the part of the email address before @.' : '');
      if (!form.reportValidity()) return;
      var fields = values();
      var snapshot = JSON.stringify(fields);
      if (fields.website) {
        showResult('Please leave the anti-spam field blank.', false);
        return;
      }
      // Only the self-hosted handler supports idempotency keys.
      if (!forward && previousBody !== snapshot) {
        previousBody = snapshot;
        retryId = window.crypto && window.crypto.randomUUID ? window.crypto.randomUUID() : null;
      }
      if (retryId) fields.requestId = retryId;
      // Never forward arbitrary form fields as provider options.
      var payload = forward ? {
        name: fields.name.trim(), email: fields.email.trim(), phone: fields.phone.trim(),
        service: fields.interest, message: fields.message.trim(), _honey: fields.website,
        _subject: 'New website consultation request | Island Integration',
        _url: 'https://www.island-integration.com/'
      } : fields;
      clearCopy();
      status.hidden = recovery.hidden = true;
      button.disabled = true;
      button.textContent = 'Sending…';
      form.setAttribute('aria-busy', 'true');
      var abort = new AbortController();
      // Slow confirmations must not prompt a second submission.
      var waiting = forward && setTimeout(function () {
        status.classList.remove('form__status--error');
        status.textContent = 'Still waiting for confirmation. Please keep this page open. This can take up to a minute.';
        status.hidden = false;
      }, 8000);
      var timeout = setTimeout(function () { abort.abort(); }, forward ? 60000 : 15000);
      try {
        var response = await fetch(destination, {
          method: 'POST',
          // Standard form encoding avoids a cross-origin JSON preflight.
          headers: forward ? { Accept: 'application/json' } :
            { 'Content-Type': 'application/json', Accept: 'application/json' },
          body: forward ? new URLSearchParams(payload) : JSON.stringify(payload),
          mode: forward ? 'cors' : 'same-origin', redirect: 'error',
          referrerPolicy: 'strict-origin',
          credentials: 'omit', signal: abort.signal
        });
        if (!forward && response.status === 422) {
          showResult('Please check your contact details and try again.', false);
          return;
        }
        var receipt = await response.json();
        if (forward) {
          // Identify activation even if the provider uses an error status.
          var notice = String(receipt.message || '') + ' ' + String(receipt.error || '');
          if (/activat|confirm your email|check your (inbox|email)/i.test(notice)) {
            recovery.hidden = false;
            showResult('The form is awaiting email confirmation. Please copy your request and email it to us, or call us directly.', false);
            return;
          }
          if (!response.ok || (receipt.success !== true && receipt.success !== 'true') || receipt.error ||
              /confirm|verif|captcha/i.test(receipt.message || '')) {
            throw new Error('Unconfirmed');
          }
        } else if (response.status !== 200 || receipt.ok !== true) {
          throw new Error('Unconfirmed');
        }
        previousBody = '';
        retryId = null;
        if (!forward && response.headers.get('X-Consultation-Preview') === '1') {
          showResult('Preview successful. No email was sent.', true);
        } else if (snapshot !== JSON.stringify(values())) {
          showResult('Your request was submitted. Changes you made while it was sending are still here and have not been sent.', true);
        } else {
          form.reset();
          setService();
          showResult('Thank you. Your consultation request was submitted.', true);
        }
      } catch (err) {
        recovery.hidden = false;
        var problem = 'We could not confirm your request.';
        if (err.name === 'AbortError') problem = 'We did not receive confirmation in time. Your request may still arrive.';
        else if (!response) problem = 'We could not connect to the form service.';
        else if (response.status === 429) problem = 'The form has received too many requests. Please try again later.';
        else if (!response.ok) problem = 'The form service returned an error (' + response.status + ').';
        else if (err.name === 'SyntaxError') problem = 'The form service returned an unexpected response.';
        showResult(problem + ' Your details are still here. Copy your request and email us, or call us directly.', false);
      } finally {
        if (waiting) clearTimeout(waiting);
        clearTimeout(timeout);
        button.disabled = false;
        button.textContent = buttonText;
        form.removeAttribute('aria-busy');
      }
    });
    form.hidden = false;
    doc.querySelector('.contact__fallback').hidden = true;

    var bar = doc.querySelector('.mobile-bar');
    var contact = doc.getElementById('contact');
    if (bar && contact) {
      var updateBar = function () {
        var bounds = contact.getBoundingClientRect();
        var hide = bounds.top < window.innerHeight && bounds.bottom > 68;
        if (bar.hidden !== hide) bar.hidden = hide;
      };
      window.addEventListener('scroll', updateBar, { passive: true });
      window.addEventListener('resize', updateBar);
      window.addEventListener('pageshow', updateBar);
      window.addEventListener('hashchange', updateBar);
      updateBar();
    }
  }

  /* ---- Footer year ----------------------------------------------------- */
  var y = doc.getElementById('year');
  if (y) y.textContent = String(new Date().getFullYear());
})();
