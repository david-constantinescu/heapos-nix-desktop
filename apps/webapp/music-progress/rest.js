// While another window has the focus, Apple Music need not draw anything: tell the page it is hidden, hold its
// animations and its silent videos (the moving album art). The song itself and the media keys carry on.
(() => {
  let resting = false;
  let held = [];
  Object.defineProperty(document, "hidden", {configurable: true, get: () => resting});
  Object.defineProperty(document, "visibilityState", {configurable: true, get: () => resting ? "hidden" : "visible"});
  const silent = video => video.muted || video.volume === 0;
  const videos = root => [...root.querySelectorAll("*")].flatMap(node => [
    ...(node.tagName === "VIDEO" ? [node] : []), ...(node.shadowRoot ? videos(node.shadowRoot) : [])]);
  const hold = thing => { thing.pause(); held.push(thing); };
  const rest = now => {
    if (now === resting) return;
    resting = now;
    if (now) {
      document.getAnimations().filter(a => a.playState === "running").forEach(hold);
      videos(document).filter(v => !v.paused && silent(v)).forEach(hold);
    } else {
      held.forEach(thing => { const started = thing.play(); if (started) started.catch(() => {}); });
      held = [];
    }
    document.dispatchEvent(new Event("visibilitychange"));
  };
  // a silent video that starts while resting (the next song's artwork) is held too
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function (...args) {
    const started = play.apply(this, args);
    if (resting && this.tagName === "VIDEO" && silent(this)) Promise.resolve(started).then(() => hold(this), () => {});
    return started;
  };
  // focus moving into a frame of the page blurs the window too: ask the document a moment later
  let wait = 0;
  const look = () => { clearTimeout(wait); wait = setTimeout(() => rest(!document.hasFocus()), 800); };
  window.addEventListener("blur", look);
  window.addEventListener("focus", look);
  look();
})();
