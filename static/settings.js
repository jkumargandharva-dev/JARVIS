// ============================================================
// JARVIS SETTINGS
// ============================================================

document.addEventListener("DOMContentLoaded", function () {

    console.log("JARVIS Settings loaded.");

    // ========================================================
    // SETTINGS STORAGE KEY
    // ========================================================

    const SETTINGS_KEY = "jarvisSettings";


    // ========================================================
    // DEFAULT SETTINGS
    // ========================================================

    const defaultSettings = {

        theme: "dark",

        wallpaperName: "",

        wallpaperType: "",

        wallpaperPreset: "",

        compactMode: false,

        animationsEnabled: true,

        saveHistory: true,

        enterToSend: true,

        showSuggestions: true,

        responseStyle: "balanced",

        useContext: true,

        confirmActions: true,

        speechPitch: 0.72,

        speechRate: 0.92,

        speechVoice: "auto",

        wakeWordEnabled: false,

        notificationsEnabled: true,

                notificationSound: true,
        sciFiSoundsEnabled: true,
        startupChimesEnabled: true,
        chatActionSoundsEnabled: true,

        accentColor: "#4f8cff",

        speechRecognitionEnabled: true,

        speechSynthesisEnabled: true,

        attachmentsEnabled: true,

        imageAttachments: true

    };


    // ========================================================
    // ALLOWED SETTING VALUES
    // ========================================================

    const allowedValues = {

        theme: [
            "system",
            "dark",
            "light",
            "navy",
            "wallpaper"
        ],

        responseStyle: [
            "balanced",
            "concise",
            "detailed",
            "professional"
        ],

        speechVoice: [
            "auto",
            "Microsoft David",
            "Microsoft Mark",
            "Google US English",
            "Alex",
            "Daniel"
        ]

    };


    // ========================================================
    // GET ELEMENT
    // ========================================================

    function getElement(id) {

        return document.getElementById(id);

    }


    // ========================================================
    // LOAD SETTINGS
    // ========================================================

    function loadSettings() {

        try {

            const saved =
                localStorage.getItem(SETTINGS_KEY);


            if (!saved) {

                return {
                    ...defaultSettings
                };

            }


            const parsed =
                JSON.parse(saved);


            if (
                !parsed ||
                typeof parsed !== "object" ||
                Array.isArray(parsed)
            ) {

                console.warn(
                    "Invalid JARVIS settings found. Using defaults."
                );

                return {
                    ...defaultSettings
                };

            }


            const mergedSettings = {
                ...defaultSettings,
                ...parsed
            };


            // ------------------------------------------------
            // Validate theme
            // ------------------------------------------------

            if (
                !allowedValues.theme.includes(
                    mergedSettings.theme
                )
            ) {

                mergedSettings.theme =
                    defaultSettings.theme;

            }


            // ------------------------------------------------
            // Validate response style
            // ------------------------------------------------

            if (
                !allowedValues.responseStyle.includes(
                    mergedSettings.responseStyle
                )
            ) {

                mergedSettings.responseStyle =
                    defaultSettings.responseStyle;

            }


            // ------------------------------------------------
            // Validate speech settings
            // ------------------------------------------------

            if (!Number.isFinite(Number(mergedSettings.speechPitch))) {
                mergedSettings.speechPitch = defaultSettings.speechPitch;
            }
            mergedSettings.speechPitch = Math.min(1.5, Math.max(0.5, Number(mergedSettings.speechPitch)));

            if (!Number.isFinite(Number(mergedSettings.speechRate))) {
                mergedSettings.speechRate = defaultSettings.speechRate;
            }
            mergedSettings.speechRate = Math.min(1.5, Math.max(0.5, Number(mergedSettings.speechRate)));

            if (!allowedValues.speechVoice.includes(mergedSettings.speechVoice)) {
                mergedSettings.speechVoice = defaultSettings.speechVoice;
            }

            if (!/^#[0-9a-fA-F]{6}$/.test(String(mergedSettings.accentColor))) {
                mergedSettings.accentColor = defaultSettings.accentColor;
            }

            // ------------------------------------------------
            // Validate boolean settings
            // ------------------------------------------------

            const booleanSettings = [

                "compactMode",
                "animationsEnabled",
                "saveHistory",
                "enterToSend",
                "showSuggestions",
                "useContext",
                "confirmActions",
                "wakeWordEnabled",
                "notificationsEnabled",
                "notificationSound",
                "sciFiSoundsEnabled",
                "startupChimesEnabled",
                "chatActionSoundsEnabled",
                "speechRecognitionEnabled",
                "speechSynthesisEnabled",
                "attachmentsEnabled",
            "imageAttachments"

            ];


            booleanSettings.forEach(
                function (settingName) {

                    if (
                        typeof mergedSettings[settingName]
                        !== "boolean"
                    ) {

                        mergedSettings[settingName] =
                            defaultSettings[settingName];

                    }

                }
            );


            return mergedSettings;

        } catch (error) {

            console.error(
                "Could not load JARVIS settings:",
                error
            );


            return {
                ...defaultSettings
            };

        }

    }


    let settings = loadSettings();

    function syncSettingsToServer() {
        fetch("/api/settings", {
            method: "PUT",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(settings)
        }).catch(function (error) {
            console.warn("JARVIS server settings sync unavailable; local settings remain active.", error);
        });
    }

    fetch("/api/settings", { credentials: "same-origin" })
        .then(function (response) { return response.ok ? response.json() : null; })
        .then(function (data) {
            if (data && data.settings && Object.keys(data.settings).length > 0) {
                settings = { ...settings, ...data.settings };
                localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
                if (typeof populateControls === "function") populateControls();
                if (typeof applyVisualSettings === "function") applyVisualSettings();
                if (typeof refreshWallpaperControls === "function") refreshWallpaperControls();
            }
        })
        .catch(function () {
            // The local-first settings path remains available if the API is unavailable.
        });


    // ========================================================
    // SAVE SETTINGS
    // ========================================================

    function saveSettings() {

        try {

            localStorage.setItem(
                SETTINGS_KEY,
                JSON.stringify(settings)
            );
            syncSettingsToServer();


            console.log(
                "JARVIS settings saved:",
                settings
            );


            // Notify other parts of the application
            window.dispatchEvent(
                new CustomEvent(
                    "jarvisSettingsChanged",
                    {
                        detail: {
                            ...settings
                        }
                    }
                )
            );


            return true;

        } catch (error) {

            console.error(
                "Could not save JARVIS settings:",
                error
            );


            return false;

        }

    }


    // ========================================================
    // APPLY THEME
    // ========================================================

    function applyTheme() {

        // Remove every theme class first

        document.body.classList.remove(
            "dark-theme",
            "light-theme",
            "blue-theme",
            "system-theme",
            "wallpaper-theme"
        );


        // ----------------------------------------------------
        // DARK
        // ----------------------------------------------------

        if (settings.theme === "dark") {

            document.body.classList.add("dark-theme");

            return;

        }


        // ----------------------------------------------------
        // LIGHT
        // ----------------------------------------------------

        if (settings.theme === "light") {

            document.body.classList.add(
                "light-theme"
            );

            return;

        }


        // ----------------------------------------------------
        // JARVIS NAVY
        // ----------------------------------------------------

        if (settings.theme === "navy") {

            document.body.classList.add(
                "blue-theme"
            );

            return;

        }


        // ----------------------------------------------------
        // SYSTEM
        // ----------------------------------------------------

        if (settings.theme === "system") {

            document.body.classList.add(
                "system-theme"
            );

            return;

        }

        // ----------------------------------------------------
        // WALLPAPER
        // ----------------------------------------------------

        if (settings.theme === "wallpaper") {

            document.body.classList.add("wallpaper-theme");

            return;

        }

    }


    // ========================================================
    // APPLY COMPACT MODE
    // ========================================================

    function applyCompactMode() {

        document.body.classList.toggle(
            "compact-mode",
            settings.compactMode
        );

    }


    // ========================================================
    // APPLY ANIMATIONS
    // ========================================================

    function applyAnimations() {

        document.body.classList.toggle(
            "no-animations",
            !settings.animationsEnabled
        );

    }

    function applyAccentColor() {
        const color = /^#[0-9a-fA-F]{6}$/.test(String(settings.accentColor)) ? settings.accentColor : defaultSettings.accentColor;
        document.documentElement.style.setProperty("--jarvis-accent", color);
        document.documentElement.style.setProperty("--jarvis-accent-glow", `${color}66`);
        document.documentElement.style.setProperty("--jarvis-accent-soft", `${color}24`);
    }


    // ========================================================
    // APPLY ALL VISUAL SETTINGS
    // ========================================================

    function applyVisualSettings() {

        applyTheme();

        applyCompactMode();

        applyAnimations();
        applyAccentColor();

    }


    // ========================================================
    // LOAD SETTINGS INTO HTML CONTROLS
    // ========================================================

    function populateControls() {

        const controls = {

            themeSelect: "value",

            compactMode: "checked",

            animationsEnabled: "checked",

            saveHistory: "checked",

            enterToSend: "checked",

            showSuggestions: "checked",

            responseStyle: "value",

            useContext: "checked",

            confirmActions: "checked",

            notificationsEnabled: "checked",

            notificationSound: "checked",

            speechRecognitionEnabled: "checked",

            speechSynthesisEnabled: "checked",

            attachmentsEnabled: "checked",

            imageAttachments: "checked",

            wakeWordEnabled: "checked",

            speechVoice: "value",

            speechPitch: "value",

            speechRate: "value"

        };


        Object.keys(controls).forEach(
            function (id) {

                const element =
                    getElement(id);


                if (!element) {

                    return;

                }


                const property =
                    controls[id];


                element[property] =
                    settings[
                        id
                    ];

            }
        );

    }


    // ========================================================
    // SETTINGS NAVIGATION
    // ========================================================

    const navigationItems =
        document.querySelectorAll(
            ".settings-nav-item"
        );


    const sections =
        document.querySelectorAll(
            ".settings-section"
        );


    function showSection(sectionId) {

        let sectionFound = false;


        sections.forEach(
            function (section) {

                const isActive =
                    section.id === sectionId;


                section.classList.toggle(
                    "active",
                    isActive
                );


                if (isActive) {

                    sectionFound = true;

                }

            }
        );


        navigationItems.forEach(
            function (item) {

                const isActive =
                    item.dataset.section === sectionId;


                item.classList.toggle(
                    "active",
                    isActive
                );


                if (isActive) {

                    item.setAttribute(
                        "aria-current",
                        "page"
                    );

                } else {

                    item.removeAttribute(
                        "aria-current"
                    );

                }

            }
        );


        if (!sectionFound) {

            console.warn(
                "Settings section not found:",
                sectionId
            );

        }

    }


    // ========================================================
    // NAVIGATION CLICK EVENTS
    // ========================================================

    navigationItems.forEach(
        function (item) {

            item.addEventListener(
                "click",
                function () {

                    const section =
                        item.dataset.section;


                    if (!section) {

                        return;

                    }


                    showSection(section);


                    history.replaceState(
                        null,
                        "",
                        "#" + section
                    );

                }
            );

        }
    );


    // ========================================================
    // OPEN SECTION FROM URL HASH
    // ========================================================

    function loadSectionFromHash() {

        const hash =
            window.location.hash.substring(1);


        if (hash) {

            const target =
                getElement(hash);


            if (target) {

                showSection(hash);

                return;

            }

        }


        showSection("profile");

    }


    // ========================================================
    // GENERIC SETTING CHANGE HANDLER
    // ========================================================

    function connectSetting(
        elementId,
        settingName,
        property,
        callback
    ) {

        const element =
            getElement(elementId);


        if (!element) {

            console.warn(
                "Setting control not found:",
                elementId
            );

            return;

        }


        element.addEventListener(
            "change",
            function () {

                const newValue =
                    element[property];


                // --------------------------------------------
                // Validate select values
                // --------------------------------------------

                if (
                    allowedValues[settingName] &&
                    !allowedValues[settingName].includes(
                        newValue
                    )
                ) {

                    console.warn(
                        "Invalid value for setting:",
                        settingName,
                        newValue
                    );


                    element[property] =
                        settings[settingName];

                    return;

                }


                settings[settingName] =
                    newValue;


                saveSettings();


                if (
                    typeof callback ===
                    "function"
                ) {

                    callback();

                }

            }
        );

    }


        connectSetting("accentColor", "accentColor", "value", function () {
        applyAccentColor();
    });

    connectSetting("accentPreset", "accentColor", "value", function () {
        const preset = getElement("accentPreset");
        const picker = getElement("accentColor");
        if (preset && picker) {
            settings.accentColor = preset.value;
            picker.value = preset.value;
            saveSettings();
            applyAccentColor();
        }
    });

    const accentPicker = getElement("accentColor");
    const accentPreset = getElement("accentPreset");
    accentPicker?.addEventListener("input", function () {
        if (/^#[0-9a-fA-F]{6}$/.test(accentPicker.value)) {
            settings.accentColor = accentPicker.value;
            if (accentPreset) accentPreset.value = settings.accentColor;
            saveSettings();
            applyAccentColor();
        }
    });
    if (accentPreset && accentPicker) {
        accentPreset.value = settings.accentColor;
        accentPicker.value = settings.accentColor;
    }

    // ========================================================
    // THEME

    // ========================================================

    connectSetting(
        "themeSelect",
        "theme",
        "value",
        function () {

            applyTheme();

            if (window.JARVISWallpaper) {
                window.JARVISWallpaper.apply(settings);
            }

        }
    );


    // ========================================================
    // WALLPAPER MEDIA
    // ========================================================

    const wallpaperFile = getElement("wallpaperFile");
    const wallpaperRemove = getElement("wallpaperRemove");
    const wallpaperName = getElement("wallpaperName");
    const wallpaperPresetButtons = document.querySelectorAll("[data-wallpaper-preset]");

    function refreshWallpaperControls() {
        if (wallpaperName) {
            wallpaperName.textContent = settings.wallpaperName || (settings.wallpaperPreset ? `Preset: ${settings.wallpaperPreset}` : "No wallpaper selected");
        }
        if (wallpaperRemove) {
            wallpaperRemove.disabled = !(settings.wallpaperName || settings.wallpaperPreset);
        }
    }

    if (wallpaperFile) {
        wallpaperFile.addEventListener("change", function () {
            const file = wallpaperFile.files && wallpaperFile.files[0];
            if (!file || !window.JARVISWallpaper) return;

            window.JARVISWallpaper.saveFile(file).then(function (record) {
                settings.theme = "wallpaper";
                settings.wallpaperName = record.name;
                settings.wallpaperType = record.type;
                settings.wallpaperPreset = "";
                saveSettings();
                populateControls();
                applyVisualSettings();
                refreshWallpaperControls();
            }).catch(function (error) {
                console.error("Could not save JARVIS wallpaper:", error);
                alert(error.message || "Could not use that wallpaper file.");
            });
        });
    }

    wallpaperPresetButtons.forEach(function (button) {
        button.addEventListener("click", function () {
            const preset = button.getAttribute("data-wallpaper-preset");
            if (!preset || !window.JARVISWallpaper || typeof window.JARVISWallpaper.savePreset !== "function") return;

            window.JARVISWallpaper.savePreset(preset).then(function (record) {
                settings.theme = "wallpaper";
                settings.wallpaperName = "";
                settings.wallpaperType = record.type;
                settings.wallpaperPreset = record.preset;
                saveSettings();
                populateControls();
                applyVisualSettings();
                refreshWallpaperControls();
                wallpaperPresetButtons.forEach(function (item) {
                    item.classList.toggle("selected", item === button);
                });
            });
        });
    });

    if (wallpaperRemove) {
        wallpaperRemove.addEventListener("click", function () {
            const remove = window.JARVISWallpaper
                ? window.JARVISWallpaper.removeFile()
                : Promise.resolve();

            remove.then(function () {
                settings.theme = "dark";
                settings.wallpaperName = "";
                settings.wallpaperType = "";
                settings.wallpaperPreset = "";
                saveSettings();
                populateControls();
                applyVisualSettings();
                refreshWallpaperControls();
                if (wallpaperFile) wallpaperFile.value = "";
            });
        });
    }

    refreshWallpaperControls();


    // ========================================================
    // COMPACT MODE
    // ========================================================

    connectSetting(
        "compactMode",
        "compactMode",
        "checked",
        function () {

            applyCompactMode();

        }
    );


    // ========================================================
    // ANIMATIONS
    // ========================================================

    connectSetting(
        "animationsEnabled",
        "animationsEnabled",
        "checked",
        function () {

            applyAnimations();

        }
    );


    // ========================================================
    // CHAT SETTINGS
    // ========================================================

    connectSetting(
        "saveHistory",
        "saveHistory",
        "checked"
    );


    connectSetting(
        "enterToSend",
        "enterToSend",
        "checked"
    );


    connectSetting(
        "showSuggestions",
        "showSuggestions",
        "checked"
    );


    // ========================================================
    // JARVIS RESPONSE STYLE
    // ========================================================

    connectSetting(
        "responseStyle",
        "responseStyle",
        "value"
    );


    connectSetting(
        "speechVoice",
        "speechVoice",
        "value"
    );


    function connectVoiceRange(elementId, settingName, outputId) {
        const element = getElement(elementId);
        const output = getElement(outputId);
        if (!element) return;

        const update = function (save) {
            const value = Math.min(1.5, Math.max(0.5, Number(element.value)));
            settings[settingName] = value;
            if (output) output.textContent = value.toFixed(2);
            if (save) saveSettings();
        };

        update(false);
        element.addEventListener("input", function () { update(false); });
        element.addEventListener("change", function () { update(true); });
    }

    connectVoiceRange("speechPitch", "speechPitch", "speechPitchValue");
    connectVoiceRange("speechRate", "speechRate", "speechRateValue");

    connectSetting(
        "wakeWordEnabled",
        "wakeWordEnabled",
        "checked"
    );

    connectSetting("speechRecognitionEnabled", "speechRecognitionEnabled", "checked");
    connectSetting("speechSynthesisEnabled", "speechSynthesisEnabled", "checked");


    // ========================================================
    // JARVIS CONTEXT
    // ========================================================

    connectSetting(
        "useContext",
        "useContext",
        "checked"
    );


    // ========================================================
    // CONFIRM ACTIONS
    // ========================================================

    connectSetting(
        "confirmActions",
        "confirmActions",
        "checked"
    );


    // ========================================================
    // NOTIFICATIONS
    // ========================================================

    connectSetting(
        "notificationsEnabled",
        "notificationsEnabled",
        "checked"
    );


    connectSetting(
        "notificationSound",
        "notificationSound",
        "checked"
    );

    connectSetting("sciFiSoundsEnabled", "sciFiSoundsEnabled", "checked");
    connectSetting("startupChimesEnabled", "startupChimesEnabled", "checked");
    connectSetting("chatActionSoundsEnabled", "chatActionSoundsEnabled", "checked");


    // ========================================================
    // ATTACHMENTS
    // ========================================================

    connectSetting(
        "attachmentsEnabled",
        "attachmentsEnabled",
        "checked"
    );


    connectSetting(
        "imageAttachments",
        "imageAttachments",
        "checked"
    );


    // ========================================================
    // CLEAR CHAT HISTORY (CUSTOM MODAL)
    // ========================================================

    const clearHistoryButton = getElement("clearHistoryButton");
    const clearHistoryModal = getElement("clearHistoryModal");
    const cancelClearButton = getElement("cancelClearButton");
    const confirmClearButton = getElement("confirmClearButton");

    if (clearHistoryButton && clearHistoryModal) {
        
        // 1. Open modal when the red settings button is clicked
        clearHistoryButton.addEventListener("click", function () {
            clearHistoryModal.classList.add("show");
        });

        // 2. Close modal if Cancel is clicked
        cancelClearButton.addEventListener("click", function () {
            clearHistoryModal.classList.remove("show");
        });

        // 3. Perform the wipe if Delete All is clicked
        confirmClearButton.addEventListener("click", function () {
            
            if (localStorage.getItem("jarvisRecentChats")) {
                localStorage.removeItem("jarvisRecentChats");
                showNotification("JARVIS chat history has been securely cleared.");
            } else {
                showNotification("There is no saved chat history to clear.");
            }
            
            // Hide modal after wiping
            clearHistoryModal.classList.remove("show");
        });

        // 4. Close modal if user clicks the dark background outside the box
        clearHistoryModal.addEventListener("click", function (event) {
            if (event.target === clearHistoryModal) {
                clearHistoryModal.classList.remove("show");
            }
        });
    }


    // ========================================================
    // JARVIS NOTIFICATION
    // ========================================================

    function showNotification(message) {

        const existing =
            document.querySelector(
                ".jarvis-settings-notification"
            );


        if (existing) {

            existing.remove();

        }


        const notification =
            document.createElement("div");


        notification.className =
            "jarvis-settings-notification";


        notification.textContent =
            message;


        notification.setAttribute(
            "role",
            "status"
        );


        document.body.appendChild(
            notification
        );


        requestAnimationFrame(
            function () {

                notification.classList.add(
                    "show"
                );

            }
        );


        setTimeout(
            function () {

                notification.classList.remove(
                    "show"
                );


                setTimeout(
                    function () {

                        if (
                            notification.isConnected
                        ) {

                            notification.remove();

                        }

                    },
                    250
                );

            },
            2800
        );

    }


    // ========================================================
    // DOCUMENTATION
    // ========================================================

    const documentationButton =
        getElement(
            "documentationButton"
        );


    if (documentationButton) {

        documentationButton.addEventListener(
            "click",
            function () {

                showNotification(
                    "JARVIS documentation will be available here."
                );

            }
        );

    }


    // ========================================================
    // REPORT PROBLEM
    // ========================================================

    const reportProblemButton =
        getElement(
            "reportProblemButton"
        );


    if (reportProblemButton) {

        reportProblemButton.addEventListener(
            "click",
            function () {

                const subject =
                    encodeURIComponent(
                        "JARVIS Problem Report"
                    );


                const body =
                    encodeURIComponent(
                        "Hello JARVIS Support,\n\nI would like to report the following problem:\n\n"
                    );


                window.location.href =
                    "mailto:support@example.com" +
                    "?subject=" +
                    subject +
                    "&body=" +
                    body;

            }
        );

    }


    // ========================================================
    // FEEDBACK
    // ========================================================

    const feedbackButton =
        getElement(
            "feedbackButton"
        );


    if (feedbackButton) {

        feedbackButton.addEventListener(
            "click",
            function () {

                const subject =
                    encodeURIComponent(
                        "JARVIS Feedback"
                    );


                const body =
                    encodeURIComponent(
                        "Hello JARVIS Team,\n\nMy feedback is:\n\n"
                    );


                window.location.href =
                    "mailto:support@example.com" +
                    "?subject=" +
                    subject +
                    "&body=" +
                    body;

            }
        );

    }


    // ========================================================
    // BACK TO CHAT
    // ========================================================

    const backToChat =
        getElement(
            "backToChat"
        );


    if (backToChat) {

        backToChat.addEventListener(
            "click",
            function () {

                window.location.href = "/";

            }
        );

    }


    // ========================================================
    // SYSTEM THEME CHANGE
    // ========================================================

    const systemTheme =
        window.matchMedia(
            "(prefers-color-scheme: dark)"
        );


    function handleSystemThemeChange() {

        if (settings.theme === "system") {

            applyTheme();

        }

    }


    if (
        typeof systemTheme.addEventListener ===
        "function"
    ) {

        systemTheme.addEventListener(
            "change",
            handleSystemThemeChange
        );

    } else if (
        typeof systemTheme.addListener ===
        "function"
    ) {

        systemTheme.addListener(
            handleSystemThemeChange
        );

    }


    // ========================================================
    // LOCAL STORAGE CHANGES
    // ========================================================

    window.addEventListener(
        "storage",
        function (event) {

            if (
                event.key !== SETTINGS_KEY ||
                !event.newValue
            ) {

                return;

            }


            try {

                const externalSettings =
                    JSON.parse(
                        event.newValue
                    );


                settings = {
                    ...defaultSettings,
                    ...externalSettings
                };


                populateControls();

                applyVisualSettings();


                console.log(
                    "JARVIS settings synchronized from another tab."
                );

            } catch (error) {

                console.error(
                    "Could not synchronize JARVIS settings:",
                    error
                );

            }

        }
    );


    // ========================================================
    // URL HASH CHANGE
    // ========================================================

    window.addEventListener(
        "hashchange",
        function () {

            loadSectionFromHash();

        }
    );


    // ========================================================
    // INITIALIZE
    // ========================================================

    populateControls();

    applyVisualSettings();

    loadSectionFromHash();


    // ========================================================
    // PUBLIC JARVIS SETTINGS API
    // ========================================================

    window.JARVISSettings = {

        // ----------------------------------------------------
        // Get all settings
        // ----------------------------------------------------

        get: function () {

            return {
                ...settings
            };

        },


        // ----------------------------------------------------
        // Get one setting
        // ----------------------------------------------------

        getSetting: function (name) {

            return settings[name];

        },


        // ----------------------------------------------------
        // Set one setting
        // ----------------------------------------------------

        set: function (name, value) {

            // -----------------------------------------------
            // Check setting exists
            // -----------------------------------------------

            if (
                !Object.prototype.hasOwnProperty.call(
                    defaultSettings,
                    name
                )
            ) {

                console.warn(
                    "Unknown JARVIS setting:",
                    name
                );

                return false;

            }


            // -----------------------------------------------
            // Validate allowed values
            // -----------------------------------------------

            if (
                allowedValues[name] &&
                !allowedValues[name].includes(value)
            ) {

                console.warn(
                    "Invalid value for JARVIS setting:",
                    name,
                    value
                );

                return false;

            }


            // -----------------------------------------------
            // Validate boolean values
            // -----------------------------------------------

            if (
                typeof defaultSettings[name] ===
                "boolean" &&
                typeof value !==
                "boolean"
            ) {

                console.warn(
                    "JARVIS setting requires a boolean:",
                    name
                );

                return false;

            }


            settings[name] = value;


            saveSettings();


            populateControls();

            applyVisualSettings();


            return true;

        },


        // ----------------------------------------------------
        // Reset everything
        // ----------------------------------------------------

        reset: function () {

            settings = {
                ...defaultSettings
            };


            saveSettings();


            populateControls();

            applyVisualSettings();


            showNotification(
                "JARVIS settings have been reset."
            );


            console.log(
                "JARVIS settings reset."
            );


            return true;

        }

    };


    // ========================================================
    // FINAL LOG
    // ========================================================

    console.log(
        "JARVIS Settings initialized successfully.",
        settings
    );

});