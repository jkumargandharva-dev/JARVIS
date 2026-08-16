/*
 * JARVIS WALLPAPER THEME
 * Local media is kept in IndexedDB instead of localStorage so videos and
 * larger images do not get truncated by settings persistence.
 */
(function () {
    "use strict";

    const DB_NAME = "jarvisWallpaperDB";
    const STORE_NAME = "media";
    const MEDIA_KEY = "activeWallpaper";
    const SETTINGS_KEY = "jarvisSettings";
    let objectUrl = null;
    let mediaElement = null;

    function readSettings() {
        try {
            return JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}");
        } catch (error) {
            return {};
        }
    }

    function openDatabase() {
        return new Promise(function (resolve, reject) {
            if (!window.indexedDB) {
                reject(new Error("IndexedDB is not available in this browser."));
                return;
            }

            const request = indexedDB.open(DB_NAME, 1);
            request.onupgradeneeded = function () {
                const database = request.result;
                if (!database.objectStoreNames.contains(STORE_NAME)) {
                    database.createObjectStore(STORE_NAME);
                }
            };
            request.onsuccess = function () { resolve(request.result); };
            request.onerror = function () { reject(request.error); };
        });
    }

    function databaseRequest(mode, operation) {
        return openDatabase().then(function (database) {
            return new Promise(function (resolve, reject) {
                const transaction = database.transaction(STORE_NAME, mode);
                const store = transaction.objectStore(STORE_NAME);
                const request = operation(store);
                request.onsuccess = function () { resolve(request.result); };
                request.onerror = function () { reject(request.error); };
                transaction.oncomplete = function () { database.close(); };
            });
        });
    }

    function ensureLayer() {
        let layer = document.getElementById("jarvisWallpaperLayer");
        if (layer) return layer;

        layer = document.createElement("div");
        layer.id = "jarvisWallpaperLayer";
        layer.className = "jarvis-wallpaper-layer";
        layer.setAttribute("aria-hidden", "true");
        document.body.prepend(layer);
        return layer;
    }

    function clearRenderedMedia() {
        const layer = document.getElementById("jarvisWallpaperLayer");
        if (mediaElement && mediaElement.tagName === "VIDEO") {
            mediaElement.pause();
            mediaElement.removeAttribute("src");
            mediaElement.load();
        }
        if (layer) layer.replaceChildren();
        if (objectUrl) {
            URL.revokeObjectURL(objectUrl);
            objectUrl = null;
        }
        mediaElement = null;
        if (loopFadeTimer) {
            window.clearTimeout(loopFadeTimer);
            loopFadeTimer = null;
        }
        loopFadeActive = false;
        if (layer) layer.classList.remove("wallpaper-loop-fade");
    }

    let loopFadeTimer = null;
    let loopFadeActive = false;

    function renderBlob(record) {
        const layer = ensureLayer();
        layer.hidden = false;
        layer.setAttribute("aria-hidden", "true");
        clearRenderedMedia();
        layer.classList.remove("wallpaper-loop-fade");
        if (loopFadeTimer) {
            window.clearTimeout(loopFadeTimer);
            loopFadeTimer = null;
        }
        loopFadeActive = false;
        if (!record || !record.blob) return;

        objectUrl = URL.createObjectURL(record.blob);
        mediaElement = document.createElement(record.type === "video" ? "video" : "img");
        mediaElement.className = "jarvis-wallpaper-media is-entering";
        mediaElement.src = objectUrl;
        mediaElement.alt = "";

        if (record.type === "video") {
            mediaElement.autoplay = true;
            mediaElement.loop = true;
            mediaElement.muted = true;
            mediaElement.playsInline = true;
            mediaElement.setAttribute("aria-hidden", "true");
            mediaElement.addEventListener("timeupdate", function () {
                if (!mediaElement.duration || loopFadeActive) return;
                if (mediaElement.currentTime >= mediaElement.duration - 0.18) {
                    loopFadeActive = true;
                    layer.classList.add("wallpaper-loop-fade");
                    loopFadeTimer = window.setTimeout(function () {
                        layer.classList.remove("wallpaper-loop-fade");
                        loopFadeActive = false;
                        loopFadeTimer = null;
                    }, 260);
                }
            });
        }

        layer.appendChild(mediaElement);
        window.requestAnimationFrame(function () {
            if (mediaElement) mediaElement.classList.add("is-visible");
        });

        if (record.type === "video") {
            const playPromise = mediaElement.play();
            if (playPromise && typeof playPromise.catch === "function") {
                playPromise.catch(function () {});
            }
        }
    }

    const PRESETS = {
        hud: "JARVIS HUD",
        nebula: "Cosmic Nebula",
        aurora: "Aurora Grid",
        deepSpace: "Deep Space"
    };

    function renderPreset(preset) {
        const layer = ensureLayer();
        layer.hidden = false;
        layer.setAttribute("aria-hidden", "true");
        clearRenderedMedia();
        layer.classList.remove("wallpaper-loop-fade");
        const presetElement = document.createElement("div");
        presetElement.className = "jarvis-wallpaper-preset preset-" + String(preset).replace(/[^a-z0-9_-]/gi, "");
        presetElement.setAttribute("aria-hidden", "true");
        layer.appendChild(presetElement);
    }

    function apply(settings) {
        const current = settings || readSettings();
        const enabled = current.theme === "wallpaper" && (current.wallpaperName || current.wallpaperPreset);
        const layer = ensureLayer();
        document.body.classList.toggle("wallpaper-theme", Boolean(enabled));
        layer.hidden = !Boolean(enabled);
        layer.setAttribute("aria-hidden", Boolean(!enabled));

        if (!enabled) {
            clearRenderedMedia();
            return Promise.resolve();
        }

        if (current.wallpaperPreset && PRESETS[current.wallpaperPreset]) {
            renderPreset(current.wallpaperPreset);
            return Promise.resolve();
        }

        return databaseRequest("readonly", function (store) {
            return store.get(MEDIA_KEY);
        }).then(function (record) {
            renderBlob(record);
        }).catch(function (error) {
            console.warn("JARVIS wallpaper could not be restored.", error);
            clearRenderedMedia();
        });
    }

    function saveFile(file) {
        if (!file || !(file.type || "").match(/^(image|video)\//)) {
            return Promise.reject(new Error("Choose an image or video file."));
        }

        const record = {
            blob: file,
            type: file.type.indexOf("video/") === 0 ? "video" : "image",
            name: file.name,
            mime: file.type,
            updatedAt: Date.now()
        };

        return databaseRequest("readwrite", function (store) {
            return store.put(record, MEDIA_KEY);
        }).then(function () {
            renderBlob(record);
            return record;
        });
    }

    function savePreset(preset) {
        if (!PRESETS[preset]) return Promise.reject(new Error("Unknown wallpaper preset."));
        renderPreset(preset);
        return Promise.resolve({
            type: "preset",
            preset: preset,
            name: PRESETS[preset]
        });
    }

    function removeFile() {
        return databaseRequest("readwrite", function (store) {
            return store.delete(MEDIA_KEY);
        }).then(function () {
            clearRenderedMedia();
        });
    }

    window.JARVISWallpaper = {
        apply: apply,
        saveFile: saveFile,
        savePreset: savePreset,
        removeFile: removeFile,
        getSettingsKey: function () { return SETTINGS_KEY; }
    };

    function boot() {
        ensureLayer();
        apply();
        window.addEventListener("jarvisSettingsChanged", function (event) {
            apply(event.detail || readSettings());
        });
        window.addEventListener("storage", function (event) {
            if (event.key === SETTINGS_KEY) apply();
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", boot, { once: true });
    } else {
        boot();
    }
})();

