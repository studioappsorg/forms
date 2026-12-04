/* FormStudio, inside an embed: tells the page around it how tall the form is, so it never
   needs a scrollbar, and when a new page (problems, thank-you) has loaded. */
(function () {
  if (window.parent === window) return;
  var last = 0;
  function send() {
    var height = Math.ceil(document.documentElement.getBoundingClientRect().height);
    if (height !== last) {
      last = height;
      window.parent.postMessage({ formstudio: 'height', height: height }, '*');
    }
  }
  if (window.ResizeObserver) new ResizeObserver(send).observe(document.documentElement);
  window.addEventListener('load', send);
  send();
  window.parent.postMessage({ formstudio: 'loaded', height: last }, '*');
})();
