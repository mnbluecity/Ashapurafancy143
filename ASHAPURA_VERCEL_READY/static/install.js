(function () {
  if ("serviceWorker" in navigator) {
    const sw = document.body.dataset.sw || "/sw.js";
    navigator.serviceWorker.register(sw).catch(() => {});
  }

  const btn = document.getElementById("install-app");
  let deferred = null;

  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferred = e;
    if (btn) btn.hidden = false;
  });

  if (btn) {
    btn.addEventListener("click", async () => {
      if (!deferred) return;
      deferred.prompt();
      await deferred.userChoice;
      deferred = null;
      btn.hidden = true;
    });
  }
})();
