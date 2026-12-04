/* FormStudio: solves the form's proof-of-work check in the background when it's sent.
   The puzzle comes from this server and is ALTCHA's format: find the number that, added
   to the salt, hashes (SHA-256) to the challenge. No third parties, no cookies. */
(function () {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();

  function start() {
    Array.prototype.forEach.call(document.querySelectorAll('form[data-pow]:not([data-pow-ready])'), watch);
  }

  function watch(form) {
    form.setAttribute('data-pow-ready', '');
    var input = form.querySelector('input[name=fs_pow]');
    var button = form.querySelector('.fs-submit');
    var busy = false;
    form.addEventListener('submit', function (event) {
      if (input.value) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      if (busy) return;
      busy = true;
      var label = button.textContent;
      button.textContent = 'Checking…';
      button.disabled = true;
      solve(form.getAttribute('data-pow')).then(function (answer) {
        input.value = answer;
        button.disabled = false;
        button.textContent = label;
        busy = false;
        if (form.requestSubmit) form.requestSubmit(); else form.submit();
      }).catch(function () {
        busy = false;
        button.disabled = false;
        button.textContent = label;
        alert('Sorry, the form could not be checked. Please try again.');
      });
    }, true);
  }

  function hex(buffer) {
    var bytes = new Uint8Array(buffer), out = '';
    for (var i = 0; i < bytes.length; i++) out += (bytes[i] < 16 ? '0' : '') + bytes[i].toString(16);
    return out;
  }

  async function solve(url) {
    var c = await (await fetch(url, { cache: 'no-store', credentials: 'omit' })).json();
    var encoder = new TextEncoder();
    for (var start = 0; start <= c.maxnumber; start += 1000) {
      var batch = [];
      for (var n = start; n < start + 1000 && n <= c.maxnumber; n++) {
        batch.push(crypto.subtle.digest('SHA-256', encoder.encode(c.salt + n)));
      }
      var hashes = await Promise.all(batch);
      for (var i = 0; i < hashes.length; i++) {
        if (hex(hashes[i]) === c.challenge) {
          return btoa(JSON.stringify({
            algorithm: c.algorithm, challenge: c.challenge, number: start + i, salt: c.salt, signature: c.signature,
          }));
        }
      }
    }
    throw new Error('not solved');
  }
})();
