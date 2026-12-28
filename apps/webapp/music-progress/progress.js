// Apple Music plays without saying how far it is (navigator.mediaSession.setPositionState), so the dock has no
// progress to show. This says it when a song starts, pauses or jumps, and Firefox counts the seconds itself:
// no timer, nothing runs in between.
(() => {
  const session = navigator.mediaSession;
  if (!session || !session.setPositionState) return;
  const watched = new WeakSet();
  let player = null;
  const music = () => { try { return window.MusicKit && window.MusicKit.getInstance(); } catch (e) { return null; } };
  const seek = event => {
    const kit = music();
    if (kit && kit.seekToTime) kit.seekToTime(event.seekTime);
    else if (player) player.currentTime = event.seekTime;
  };
  const say = () => {
    const kit = music();
    let duration = kit && kit.currentPlaybackDuration, position = kit && kit.currentPlaybackTime;
    if (!(duration > 0)) { duration = player.duration; position = player.currentTime; }
    if (!(duration > 0) || !isFinite(duration)) return;
    try {
      session.setPositionState({duration, position: Math.min(Math.max(position || 0, 0), duration),
                                playbackRate: player.playbackRate || 1});
      session.setActionHandler("seekto", seek);
    } catch (e) { /* a song changing under our feet: the next event says it again */ }
  };
  const watch = element => {
    if (watched.has(element)) return;
    watched.add(element);
    for (const name of ["playing", "pause", "seeked", "durationchange", "ratechange"])
      element.addEventListener(name, () => { player = element; say(); });
  };
  // whatever starts playing gets watched, whether or not it is part of the page
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function (...args) { watch(this); return play.apply(this, args); };
  document.addEventListener("play", event => watch(event.target), true);
})();
