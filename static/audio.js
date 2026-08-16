/* JARVIS optional interface sound effects */
(function () {
    "use strict";

    const SETTINGS_KEY = "jarvisSettings";
    let audioContext = null;

    function settings() {
        try {
            return JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}");
        } catch (error) {
            return {};
        }
    }

    function categoryEnabled(category) {
        const current = settings();
        if (current.notificationsEnabled === false) return false;
        if (current.notificationSound === false) return false;
        if (category === "scifi") return current.sciFiSoundsEnabled !== false;
        if (category === "startup") return current.startupChimesEnabled !== false;
        if (category === "chat") return current.chatActionSoundsEnabled !== false;
        return false;
    }

    function context() {
        const AudioContext = window.AudioContext || window.webkitAudioContext;
        if (!AudioContext) return null;
        audioContext ||= new AudioContext();
        if (audioContext.state === "suspended") audioContext.resume().catch(() => {});
        return audioContext;
    }

    function tone(frequency, duration, offset, type = "sine", volume = 0.035, category = "scifi") {
        if (!categoryEnabled(category)) return;
        const ctx = context();
        if (!ctx) return;
        const now = ctx.currentTime + (offset || 0);
        const oscillator = ctx.createOscillator();
        const gain = ctx.createGain();
        oscillator.type = type;
        oscillator.frequency.setValueAtTime(frequency, now);
        gain.gain.setValueAtTime(0.0001, now);
        gain.gain.exponentialRampToValueAtTime(volume, now + 0.012);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + duration);
        oscillator.connect(gain).connect(ctx.destination);
        oscillator.start(now);
        oscillator.stop(now + duration + 0.03);
    }

    const sounds = {
        click() { tone(720, 0.07, 0, "square", 0.018, "scifi"); },
        send() { tone(440, 0.09, 0, "triangle", 0.022, "chat"); tone(660, 0.12, 0.07, "triangle", 0.024, "chat"); },
        receive() { tone(520, 0.12, 0, "sine", 0.025, "chat"); tone(780, 0.18, 0.1, "sine", 0.03, "chat"); },
        startup() { tone(330, 0.16, 0, "sine", 0.02, "startup"); tone(495, 0.16, 0.12, "sine", 0.022, "startup"); tone(740, 0.28, 0.24, "sine", 0.026, "startup"); },
        listening() { tone(600, 0.1, 0, "triangle", 0.02, "chat"); },
        speaking() { tone(470, 0.06, 0, "sine", 0.014, "chat"); }
    };

    window.JARVISSounds = sounds;
    document.addEventListener("click", event => {
        const target = event.target.closest("button, .suggestion-card, .sidebar-item");
        if (target && !target.disabled) sounds.click();
    }, true);

    window.addEventListener("load", () => sounds.startup());
})();

window.addEventListener("jarvisSettingsChanged", () => {
    // Settings are read lazily for every cue; no audio is produced here.
});
