// ============================================
// JARVIS - MAIN JAVASCRIPT
// ============================================

// ============================================
// GET HTML ELEMENTS
// ============================================

const promptBox = document.getElementById("prompt");
const askButton = document.getElementById("askButton");
const chatBody = document.getElementById("chatBody");
const composerStatus = document.getElementById("composerStatus");
const voiceVisualizer = document.getElementById("voiceVisualizer");
const voiceInputButton = document.getElementById("voiceInputButton");
const voicePermissionModal = document.getElementById("voicePermissionModal");
const allowVoicePermissionButton = document.getElementById("allowVoicePermissionButton");
const cancelVoicePermissionButton = document.getElementById("cancelVoicePermissionButton");
const closeVoicePermissionButton = document.getElementById("closeVoicePermissionButton");
const newChatButton = document.getElementById("newChatButton");
let suggestionCards = document.querySelectorAll(".suggestion-card");
const historyList = document.querySelector(".history-list");
const historySection = document.querySelector(".history-section");
const sidebarToggle = document.getElementById("sidebarToggle");
const appContainer = document.querySelector(".app-container");
const exploreWorkspace = document.getElementById("exploreWorkspace");
const explorePersonaName = document.getElementById("activePersonaName");
const explorePersonaOptions = document.querySelectorAll(".persona-option");
const exploreImageAnalyzer = document.getElementById("exploreImageAnalyzer");

// Attachment Elements
const attachButton = document.getElementById("attachButton");
const attachmentMenu = document.getElementById("attachmentMenu");
const attachmentPreview = document.getElementById("attachmentPreview");
const photoOption = document.getElementById("photoOption");
const cameraOption = document.getElementById("cameraOption");
const fileOption = document.getElementById("fileOption");
const photoInput = document.getElementById("photoInput");
const cameraInput = document.getElementById("cameraInput"); // Kept as fallback
const fileInput = document.getElementById("fileInput");

// Camera Modal Elements
const cameraModal = document.getElementById("cameraModal");
const cameraStream = document.getElementById("cameraStream");
const cameraCanvas = document.getElementById("cameraCanvas");
const closeCameraButton = document.getElementById("closeCameraButton");
const capturePhotoButton = document.getElementById("capturePhotoButton");


// ============================================
// STATE VARIABLES
// ============================================

let isTemporaryChat = false;
let currentAttachment = null;
let currentChatId = null;
let liveVideoTrack = null;

function loadRecentChatsSafely() {
    try {
        const raw = localStorage.getItem("jarvisRecentChats");
        if (!raw) return [];
        const parsed = JSON.parse(raw);
        return Array.isArray(parsed) ? parsed : [];
    } catch (error) {
        console.warn("JARVIS chat history was invalid and has been reset.", error);
        return [];
    }
}

let recentChats = loadRecentChatsSafely();
let persistenceReady = false;

async function persistenceRequest(url, options = {}) {
    const response = await fetch(url, {
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", ...(options.headers || {}) },
        ...options
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Persistence request failed");
    return data;
}

function serverMessagesToLocal(messages) {
    return (messages || []).map(message => ({
        sender: message.role === "user" ? "You" : "JARVIS",
        message: message.content || "",
        type: message.role === "user" ? "user-message" : "assistant-message"
    }));
}

async function loadAuthenticatedPersistence() {
    try {
        const settingsData = await persistenceRequest("/api/settings", { method: "GET" });
        const serverSettings = settingsData.settings || {};
        const localRaw = localStorage.getItem("jarvisSettings");
        const localSettings = localRaw ? JSON.parse(localRaw) : {};
        if (Object.keys(serverSettings).length > 0) {
            localStorage.setItem("jarvisSettings", JSON.stringify(serverSettings));
        } else if (Object.keys(localSettings).length > 0) {
            await persistenceRequest("/api/settings", { method: "PUT", body: JSON.stringify(localSettings) });
        }

        let data = await persistenceRequest("/api/conversations", { method: "GET" });
        if ((!data.conversations || data.conversations.length === 0) && recentChats.length > 0) {
            const shouldImport = window.confirm("Import your existing browser chat history into this account?");
            if (shouldImport) {
                const imported = await persistenceRequest("/api/import-local-history", {
                    method: "POST",
                    body: JSON.stringify({
                        conversations: recentChats.map(chat => ({
                            title: chat.title,
                            messages: (chat.messages || []).map(message => ({
                                role: message.type === "user-message" ? "user" : "assistant",
                                text: message.message
                            }))
                        }))
                    })
                });
                if (imported.imported > 0) data = await persistenceRequest("/api/conversations", { method: "GET" });
            }
        }

        if (data.conversations && data.conversations.length > 0) {
            const loaded = await Promise.all(data.conversations.map(async conversation => {
                const detail = await persistenceRequest(`/api/conversations/${conversation.id}`, { method: "GET" });
                return {
                    id: conversation.id,
                    serverId: conversation.id,
                    title: conversation.title,
                    pinned: Boolean(conversation.is_pinned),
                    updatedAt: conversation.updated_at,
                    messages: serverMessagesToLocal(detail.messages)
                };
            }));
            recentChats = loaded;
            currentChatId = null;
            renderRecentChats();
        }
        persistenceReady = true;
    } catch (error) {
        console.warn("JARVIS account persistence is unavailable; using local browser storage.", error);
    }
}

async function ensureServerConversation(chat) {
    if (!persistenceReady || isTemporaryChat || !chat || chat.serverId) return chat?.serverId || null;
    try {
        const data = await persistenceRequest("/api/conversations", {
            method: "POST",
            body: JSON.stringify({ title: chat.title, temporary: false })
        });
        chat.serverId = data.conversationId;
        return chat.serverId;
    } catch (error) {
        console.warn("JARVIS could not create a server conversation; local history remains active.", error);
        return null;
    }
}

// Normalize old chat data
recentChats = recentChats.map(function (chat) {
    return {
        ...chat,
        messages: Array.isArray(chat.messages) ? chat.messages : []
    };
});


// Workspace scrolling is controlled by the main chat body. Do not turn an
// inner workspace into a second flex/scroll container, because that changes
// the available height of the composer.
if (historySection) {
    historySection.style.minHeight = "0";
    historySection.style.overflowX = "hidden";
    historySection.style.overscrollBehavior = "contain";
}


// ============================================
// SAVE ORIGINAL WELCOME SCREEN
// ============================================

const initialChatHTML = chatBody ? chatBody.innerHTML : "";


// ============================================
// SAVE RECENT CHATS
// ============================================

function saveRecentChats() {
    let currentSettings = {};
    try {
        const rawSettings = localStorage.getItem("jarvisSettings");
        currentSettings = rawSettings ? JSON.parse(rawSettings) : {};
    } catch (error) {
        console.warn("JARVIS settings could not be read while saving history.", error);
    }

    // Temporary chats and the explicit Save History preference are both
    // non-persistent modes. Keep the in-memory state available for the
    // current conversation, but never write it to localStorage.
    if (isTemporaryChat === true || currentSettings.saveHistory === false) {
        return;
    }

    localStorage.setItem(
        "jarvisRecentChats",
        JSON.stringify(recentChats)
    );
}


// ============================================
// CREATE A CHAT MESSAGE
// ============================================

function appendInlineMarkdown(parent, value) {
    const source = String(value || "");
    const tokenPattern = /(\*\*[^*]+\*\*|`[^`]+`|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\))/g;
    let lastIndex = 0;
    let match;

    while ((match = tokenPattern.exec(source)) !== null) {
        if (match.index > lastIndex) {
            parent.appendChild(document.createTextNode(source.slice(lastIndex, match.index)));
        }

        const token = match[0];
        if (token.startsWith("**")) {
            const strong = document.createElement("strong");
            strong.textContent = token.slice(2, -2);
            parent.appendChild(strong);
        } else if (token.startsWith("`")) {
            const code = document.createElement("code");
            code.textContent = token.slice(1, -1);
            parent.appendChild(code);
        } else {
            const link = document.createElement("a");
            link.href = match[3];
            link.textContent = match[2];
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            parent.appendChild(link);
        }
        lastIndex = tokenPattern.lastIndex;
    }

    if (lastIndex < source.length) {
        parent.appendChild(document.createTextNode(source.slice(lastIndex)));
    }
}

function renderAssistantMessage(parent, message) {
    const lines = String(message || "").split(/\\r?\\n/);
    let list = null;
    let listType = null;
    let codeLines = null;

    function closeList() {
        if (list) parent.appendChild(list);
        list = null;
        listType = null;
    }

    function closeCode() {
        if (!codeLines) return;
        const pre = document.createElement("pre");
        const code = document.createElement("code");
        code.textContent = codeLines.join("\\n");
        pre.appendChild(code);
        parent.appendChild(pre);
        codeLines = null;
    }

    lines.forEach(line => {
        if (line.trim().startsWith("```")) {
            closeList();
            if (codeLines) closeCode();
            else codeLines = [];
            return;
        }
        if (codeLines) {
            codeLines.push(line);
            return;
        }

        const heading = line.match(/^\\s*(#{1,3})\\s+(.+)$/);
        const bullet = line.match(/^\\s*[-*]\\s+(.+)$/);
        const numbered = line.match(/^\\s*\\d+[.)]\\s+(.+)$/);

        if (heading) {
            closeList();
            const headingElement = document.createElement(`h${Math.min(heading[1].length + 1, 4)}`);
            appendInlineMarkdown(headingElement, heading[2]);
            parent.appendChild(headingElement);
        } else if (bullet || numbered) {
            const desiredType = bullet ? "ul" : "ol";
            if (!list || listType !== desiredType) {
                closeList();
                list = document.createElement(desiredType);
                listType = desiredType;
            }
            const item = document.createElement("li");
            appendInlineMarkdown(item, (bullet || numbered)[1]);
            list.appendChild(item);
        } else if (line.trim() === "") {
            closeList();
        } else {
            closeList();
            const paragraph = document.createElement("p");
            appendInlineMarkdown(paragraph, line);
            parent.appendChild(paragraph);
        }
    });

    closeList();
    closeCode();
}

async function copyAssistantMessage(message, button) {
    try {
        await navigator.clipboard.writeText(String(message || ""));
        button.textContent = "Copied";
        button.classList.add("copied");
        window.setTimeout(() => {
            button.textContent = "Copy";
            button.classList.remove("copied");
        }, 1400);
    } catch (error) {
        button.textContent = "Copy failed";
        window.setTimeout(() => { button.textContent = "Copy"; }, 1400);
    }
}

let activeSpeechButton = null;

function speechTextFromMessage(message) {
    return String(message || "")
        .replace(/```[\s\S]*?```/g, " code block omitted ")
        .replace(/[#*_`]/g, "")
        .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
        .replace(/\s+/g, " ")
        .trim();
}

function getVoicePreferences() {
    const defaults = {
        speechPitch: 0.72,
        speechRate: 0.92,
        speechVoice: "auto",
        wakeWordEnabled: false,
        speechRecognitionEnabled: true,
        speechSynthesisEnabled: true
    };

    try {
        const stored = JSON.parse(localStorage.getItem("jarvisSettings") || "{}");
        return {
            ...defaults,
            ...stored,
            speechPitch: Math.min(1.5, Math.max(0.5, Number(stored.speechPitch ?? defaults.speechPitch))),
            speechRate: Math.min(1.5, Math.max(0.5, Number(stored.speechRate ?? defaults.speechRate)))
        };
    } catch (error) {
        return defaults;
    }
}

function getJarvisSpeechVoice(preferredName = "auto") {
    if (!("speechSynthesis" in window)) return null;
    const voices = window.speechSynthesis.getVoices();
    if (!voices.length) return null;

    const englishVoices = voices.filter(voice => /^en(-|_|$)/i.test(voice.lang));
    const candidates = englishVoices.length ? englishVoices : voices;
    const preferredNames = [
        "Microsoft David",
        "Microsoft Mark",
        "Google US English",
        "Alex",
        "Daniel",
        "English Male"
    ];

    if (preferredName && preferredName !== "auto") {
        const preferred = candidates.find(voice => voice.name.toLowerCase().includes(preferredName.toLowerCase()));
        if (preferred) return preferred;
    }

    return preferredNames.reduce((best, name) => {
        if (best) return best;
        return candidates.find(voice => voice.name.toLowerCase().includes(name.toLowerCase())) || null;
    }, null) || candidates.find(voice => /male|david|mark|alex|daniel/i.test(voice.name)) || candidates[0];
}

function stopSpeaking() {
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    setVoiceVisualizer(null);
    if (activeSpeechButton) {
        activeSpeechButton.textContent = "Read aloud";
        activeSpeechButton.classList.remove("active");
        activeSpeechButton = null;
    }
}

function speakAssistantMessage(message, button) {
    if (getVoicePreferences().speechSynthesisEnabled === false) {
        if (composerStatus) composerStatus.textContent = "Voice synthesis is disabled in Settings.";
        return;
    }
    if (!("speechSynthesis" in window) || !("SpeechSynthesisUtterance" in window)) {
        if (composerStatus) composerStatus.textContent = "Spoken replies are not supported in this browser.";
        return;
    }

    if (activeSpeechButton === button) {
        stopSpeaking();
        if (composerStatus) composerStatus.textContent = isTemporaryChat ? "Temporary Chat · not saved" : "Ready";
        return;
    }

    stopSpeaking();
    const text = speechTextFromMessage(message);
    if (!text) return;

    const utterance = new SpeechSynthesisUtterance(text);
    const voicePreferences = getVoicePreferences();
    const jarvisVoice = getJarvisSpeechVoice(voicePreferences.speechVoice);
    if (jarvisVoice) utterance.voice = jarvisVoice;
    utterance.lang = jarvisVoice?.lang || "en-US";
    utterance.rate = voicePreferences.speechRate;
    utterance.pitch = voicePreferences.speechPitch;
    utterance.volume = 1;
    utterance.onstart = () => {
        activeSpeechButton = button;
        setVoiceVisualizer("speaking");
        button.textContent = "Stop";
        button.classList.add("active");
        if (composerStatus) composerStatus.textContent = "JARVIS is speaking…";
    };
    utterance.onend = () => {
        if (activeSpeechButton === button) {
            setVoiceVisualizer(null);
            activeSpeechButton = null;
            button.textContent = "Read aloud";
            button.classList.remove("active");
        }
        if (composerStatus) composerStatus.textContent = isTemporaryChat ? "Temporary Chat · not saved" : "Ready";
    };
    utterance.onerror = utterance.onend;
    window.speechSynthesis.speak(utterance);
}

const SpeechRecognitionAPI = window.SpeechRecognition || window.webkitSpeechRecognition;
const VOICE_PERMISSION_GRANTED_KEY = "jarvisVoicePermissionGranted";
let speechRecognition = null;
let isListening = false;

function hasGrantedVoicePermission() {
    try {
        return localStorage.getItem(VOICE_PERMISSION_GRANTED_KEY) === "true";
    } catch (error) {
        return false;
    }
}

function markVoicePermissionGranted() {
    try {
        localStorage.setItem(VOICE_PERMISSION_GRANTED_KEY, "true");
    } catch (error) {
        // Voice input remains usable if localStorage is unavailable.
    }
}

function clearVoicePermissionGranted() {
    try {
        localStorage.removeItem(VOICE_PERMISSION_GRANTED_KEY);
    } catch (error) {
        // Ignore storage failures; browser permission handling still applies.
    }
}

function setVoiceVisualizer(mode) {
    if (!voiceVisualizer) return;
    const active = mode === "listening" || mode === "speaking";
    voiceVisualizer.hidden = !active;
    voiceVisualizer.classList.toggle("listening", mode === "listening");
    voiceVisualizer.classList.toggle("speaking", mode === "speaking");
    voiceVisualizer.setAttribute("aria-label", active ? `${mode === "listening" ? "Listening" : "Speaking"} visualizer` : "");
}

function setVoiceInputState(listening) {
    isListening = listening;
    setVoiceVisualizer(listening ? "listening" : null);
    if (!voiceInputButton) return;
    voiceInputButton.classList.toggle("active", listening);
    voiceInputButton.setAttribute("aria-label", listening ? "Stop voice input" : "Start voice input");
    voiceInputButton.title = listening ? "Stop voice input" : "Voice input";
}

function closeVoicePermissionModal() {
    if (!voicePermissionModal) return;
    const scrollTop = window.scrollY;
    voicePermissionModal.hidden = true;
    try {
        voiceInputButton?.focus({ preventScroll: true });
    } catch (error) {
        voiceInputButton?.focus();
    }
    window.scrollTo(0, scrollTop);
}

function showVoicePermissionModal() {
    if (!voicePermissionModal) return;
    const scrollTop = window.scrollY;
    voicePermissionModal.hidden = false;
    window.setTimeout(() => {
        try {
            allowVoicePermissionButton?.focus({ preventScroll: true });
        } catch (error) {
            allowVoicePermissionButton?.focus();
        }
        window.scrollTo(0, scrollTop);
    }, 0);
}

function initializeVoiceInput() {
    if (!voiceInputButton) return;
        if (getVoicePreferences().speechRecognitionEnabled === false) {
        // Keep the button clickable so the user receives a visible explanation
        // instead of experiencing a silent disabled control.
        voiceInputButton.disabled = false;
        voiceInputButton.title = "Enable speech recognition in Settings";
        if (composerStatus) composerStatus.textContent = "Speech recognition is disabled in Settings";
        return;
    }
    if (!SpeechRecognitionAPI) {
        voiceInputButton.disabled = false;
        voiceInputButton.title = "Voice input is not supported in this browser";
        if (composerStatus) composerStatus.textContent = "Voice input is not supported in this browser";
        return;
    }

    voiceInputButton.disabled = false;
    speechRecognition = new SpeechRecognitionAPI();

    speechRecognition.continuous = false;
    speechRecognition.interimResults = true;
    speechRecognition.maxAlternatives = 1;
    speechRecognition.lang = document.documentElement.lang || navigator.language || "en-US";

    speechRecognition.onstart = () => {
        markVoicePermissionGranted();
        setVoiceInputState(true);
        if (composerStatus) composerStatus.textContent = "Listening…";
    };

    speechRecognition.onresult = event => {
        const transcript = Array.from(event.results)
            .map(result => result[0].transcript)
            .join("");
        if (promptBox) {
            promptBox.value = transcript;
            promptBox.dispatchEvent(new Event("input", { bubbles: true }));
        }
    };

    speechRecognition.onerror = event => {
        clearVoicePermissionGranted();
        setVoiceInputState(false);
        const message = event.error === "not-allowed"
            ? "Microphone permission was denied."
            : "Voice input could not start.";
        if (composerStatus) composerStatus.textContent = message;
    };

    speechRecognition.onend = () => {
        setVoiceInputState(false);
        if (composerStatus && !isListening) composerStatus.textContent = promptBox?.value ? "Voice text ready" : "Ready";
        if (getVoicePreferences().wakeWordEnabled === true && typeof window.configureJARVISWakeWord === "function") {
            window.setTimeout(window.configureJARVISWakeWord, 180);
        }
    };

    const startVoiceRecognition = async () => {
        if (!speechRecognition || isListening) return;

        try {
            // Do not require getUserMedia as a separate preflight. SpeechRecognition
            // requests microphone access itself, and getUserMedia is unavailable
            // on some otherwise-supported browser contexts (for example an HTTP
            // LAN/Tailscale address). Requiring it here made the mic appear dead.
            speechRecognition.start();
        } catch (error) {
            setVoiceInputState(false);
            const errorName = error?.name || "";
            const message = errorName === "NotAllowedError" || errorName === "PermissionDeniedError"
                ? "Microphone permission was denied. Allow microphone access for this site and try again."
                : errorName === "InvalidStateError"
                    ? "Microphone is already starting. Try again in a moment."
                    : !window.isSecureContext && !["localhost", "127.0.0.1"].includes(window.location.hostname)
                        ? "Voice input requires HTTPS or localhost."
                        : "Voice input could not start. Check the browser microphone permission and selected input device.";
            if (composerStatus) composerStatus.textContent = message;
        }
    };

    let wakeWordRecognition = null;
    let wakeWordShouldRun = false;
    let wakeWordActivationPending = false;
    let wakeWordRestartTimer = null;

    const stopWakeWordListener = () => {
        wakeWordShouldRun = false;
        wakeWordActivationPending = false;
        if (wakeWordRestartTimer) {
            window.clearTimeout(wakeWordRestartTimer);
            wakeWordRestartTimer = null;
        }
        if (wakeWordRecognition) {
            try { wakeWordRecognition.stop(); } catch (error) { /* already stopped */ }
            wakeWordRecognition = null;
        }
    };

    const startWakeWordListener = () => {
        if (!wakeWordShouldRun || isListening || !SpeechRecognitionAPI || wakeWordRecognition) return;

        wakeWordRecognition = new SpeechRecognitionAPI();
        wakeWordRecognition.continuous = true;
        wakeWordRecognition.interimResults = true;
        wakeWordRecognition.lang = document.documentElement.lang || "en-US";

        wakeWordRecognition.onstart = () => {
            if (composerStatus) composerStatus.textContent = 'Wake word active · Say “Hey JARVIS”';
        };

        wakeWordRecognition.onresult = event => {
            const transcript = Array.from(event.results)
                .map(result => result[0].transcript)
                .join(" ")
                .toLowerCase();

            if (/\bhey\s+jarvis\b/.test(transcript)) {
                wakeWordActivationPending = true;
                if (composerStatus) composerStatus.textContent = "Wake word detected · Listening…";
                try { wakeWordRecognition.stop(); } catch (error) { /* recognition is ending */ }
            }
        };

        wakeWordRecognition.onerror = event => {
            wakeWordRecognition = null;
            if (event.error === "not-allowed") {
                wakeWordShouldRun = false;
                clearVoicePermissionGranted();
                if (composerStatus) composerStatus.textContent = "Wake word microphone access was denied.";
                return;
            }
            if (wakeWordShouldRun) {
                wakeWordRestartTimer = window.setTimeout(startWakeWordListener, 800);
            }
        };

        wakeWordRecognition.onend = () => {
            wakeWordRecognition = null;
            if (wakeWordActivationPending) {
                wakeWordActivationPending = false;
                window.setTimeout(startVoiceRecognition, 180);
                return;
            }
            if (wakeWordShouldRun) {
                wakeWordRestartTimer = window.setTimeout(startWakeWordListener, 500);
            }
        };

        try {
            wakeWordRecognition.start();
        } catch (error) {
            wakeWordRecognition = null;
        }
    };

    const configureWakeWord = () => {
        const enabled = getVoicePreferences().wakeWordEnabled === true;
        if (!enabled || !hasGrantedVoicePermission()) {
            stopWakeWordListener();
            if (composerStatus && !isListening && !enabled) {
                composerStatus.textContent = isTemporaryChat ? "Temporary Chat · not saved" : "Ready";
            }
            return;
        }
        wakeWordShouldRun = true;
        startWakeWordListener();
    };

    window.configureJARVISWakeWord = configureWakeWord;

    voiceInputButton.addEventListener("click", event => {
        event.preventDefault();
        event.stopPropagation();
                if (isListening) {
            try { speechRecognition?.stop(); } catch (error) { /* already stopping */ }
            return;
        }
        if (getVoicePreferences().speechRecognitionEnabled === false) {
            if (composerStatus) composerStatus.textContent = "Enable speech recognition in Settings first.";
            return;
        }
        if (!SpeechRecognitionAPI || !speechRecognition) {
            if (composerStatus) composerStatus.textContent = "Voice input is not supported in this browser.";
            return;
        }
        if (wakeWordRecognition) stopWakeWordListener();

        if (hasGrantedVoicePermission()) {
            void startVoiceRecognition();
        } else {
            showVoicePermissionModal();
        }
    });

    allowVoicePermissionButton?.addEventListener("click", async event => {
        event.preventDefault();
        event.stopPropagation();
        closeVoicePermissionModal();
        await startVoiceRecognition();
    });

    cancelVoicePermissionButton?.addEventListener("click", closeVoicePermissionModal);
    closeVoicePermissionButton?.addEventListener("click", closeVoicePermissionModal);

    voicePermissionModal?.addEventListener("click", event => {
        if (event.target === voicePermissionModal) closeVoicePermissionModal();
    });

    document.addEventListener("keydown", event => {
        if (event.key === "Escape" && voicePermissionModal && !voicePermissionModal.hidden) {
            closeVoicePermissionModal();
        }
    });
}

function addMessage(sender, message, type) {
    const messageDiv = document.createElement("div");
    messageDiv.classList.add("message", type);
    messageDiv.dataset.rawMessage = String(message || "");

    const labelDiv = document.createElement("div");
    labelDiv.classList.add("message-label");

    const senderName = document.createElement("strong");
    senderName.textContent = sender;

    // Show the globe avatar only for JARVIS. The user sender name is already
    // rendered as text, so adding a second "You" avatar creates "You You".
    if (type === "assistant-message") {
        const avatar = document.createElement("div");
        avatar.classList.add("avatar");
        avatar.textContent = "🌐";
        avatar.setAttribute("aria-label", "JARVIS globe logo");
        labelDiv.appendChild(avatar);
    }
    labelDiv.appendChild(senderName);

    const messageContent = document.createElement("div");
    messageContent.classList.add("message-content");

    if (type === "assistant-message" && message !== "Thinking...") {
        renderAssistantMessage(messageContent, message);
        const actions = document.createElement("div");
        actions.className = "message-actions";
        const copyButton = document.createElement("button");
        copyButton.type = "button";
        copyButton.className = "message-action-button";
        copyButton.textContent = "Copy";
        copyButton.setAttribute("aria-label", "Copy JARVIS response");
        copyButton.addEventListener("click", () => copyAssistantMessage(message, copyButton));
        actions.appendChild(copyButton);

        const speakButton = document.createElement("button");
        speakButton.type = "button";
        speakButton.className = "message-action-button speak-button";
        speakButton.textContent = "Read aloud";
        speakButton.setAttribute("aria-label", "Read JARVIS response aloud");
        speakButton.addEventListener("click", () => speakAssistantMessage(message, speakButton));
        actions.appendChild(speakButton);

        messageContent.appendChild(actions);
    } else {
        const messageText = document.createElement("p");
        messageText.textContent = message;
        messageContent.appendChild(messageText);
    }

    messageDiv.appendChild(labelDiv);
    messageDiv.appendChild(messageContent);

    if (chatBody) {
        chatBody.appendChild(messageDiv);
        chatBody.scrollTop = chatBody.scrollHeight;

        
    }

    return messageDiv;
}


// ============================================
// SAVE MESSAGE TO CURRENT CHAT
// ============================================

function saveMessageToCurrentChat(sender, message, type) {
    if (currentChatId === null) return;

    const chat = recentChats.find(item => String(item.id) === String(currentChatId));
    if (!chat) return;

    if (!Array.isArray(chat.messages)) {
        chat.messages = [];
    }

    chat.messages.push({
        sender: sender,
        message: message,
        type: type
    });

    saveRecentChats();
}


// ============================================
// ADD RECENT CHAT
// ============================================

function addRecentChat(question) {
    if (!question) return null;
    question = question.trim();
    if (question === "") return null;

    const lowerQuestion = question.toLowerCase();
    let title;

    if (
        lowerQuestion === "hi" ||
        lowerQuestion === "hello" ||
        lowerQuestion === "hey" ||
        lowerQuestion === "hi jarvis" ||
        lowerQuestion === "hello jarvis"
    ) {
        title = "Basic interaction";
    } else {
        title = question;
    }

    const duplicate = recentChats.find(chat => chat.title === title);

    if (duplicate) {
        if (!Array.isArray(duplicate.messages)) {
            duplicate.messages = [];
        }
        currentChatId = duplicate.id;
        saveRecentChats();
        renderRecentChats();
        return duplicate;
    }

    const newChat = {
        id: Date.now(),
        title: title,
        pinned: false,
        messages: []
    };

    currentChatId = newChat.id;
    recentChats.unshift(newChat);

    limitRecentChats();
    saveRecentChats();
    renderRecentChats();

    return newChat;
}


// ============================================
// LIMIT RECENT CHATS
// ============================================

function limitRecentChats() {
    // The archive keeps the complete user-scoped collection. The sidebar
    // renderer limits only what it displays, so older chats remain searchable.
    if (currentChatId !== null && !recentChats.some(chat => String(chat.id) === String(currentChatId))) {
        currentChatId = null;
    }
}


// ============================================
// DELETE MODAL
// ============================================

const deleteModal = document.getElementById("deleteModal");
const deleteModalText = document.getElementById("deleteModalText");
const cancelDeleteButton = document.getElementById("cancelDeleteButton");
const confirmDeleteButton = document.getElementById("confirmDeleteButton");
let chatToDelete = null;

function openDeleteModal(chatItem, chatText) {
    chatToDelete = chatItem;
    if (deleteModalText) {
        deleteModalText.textContent = `Do you really want to delete "${chatText}"?`;
    }
    if (deleteModal) {
        deleteModal.classList.add("show");
    }
}

function closeDeleteModal() {
    if (deleteModal) {
        deleteModal.classList.remove("show");
    }
    chatToDelete = null;
}

if (cancelDeleteButton) {
    cancelDeleteButton.addEventListener("click", closeDeleteModal);
}

if (confirmDeleteButton) {
    confirmDeleteButton.addEventListener("click", function () {
        if (!chatToDelete) {
            closeDeleteModal();
            return;
        }

        const chatId = chatToDelete.dataset.chatId;

        const deletedChat = recentChats.find(chat => String(chat.id) === String(chatId));
        recentChats = recentChats.filter(chat => String(chat.id) !== String(chatId));
        if (deletedChat && deletedChat.serverId) {
            persistenceRequest(`/api/conversations/${deletedChat.serverId}`, { method: "DELETE" }).catch(error => {
                console.warn("JARVIS could not delete the server conversation.", error);
            });
        }

        if (String(currentChatId) === String(chatId)) {
            currentChatId = null;
            restoreWelcomeScreen();
        }

        saveRecentChats();
        renderRecentChats();
        closeDeleteModal();
    });
}

if (deleteModal) {
    deleteModal.addEventListener("click", function (event) {
        if (event.target === deleteModal) {
            closeDeleteModal();
        }
    });
}

document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && deleteModal && deleteModal.classList.contains("show")) {
        closeDeleteModal();
    }
});


// ============================================
// RENDER RECENT CHATS
// ============================================

function renderRecentChats() {
    if (!historyList) return;
    historyList.innerHTML = "";

    const sortedChats = [...recentChats].sort((a, b) => {
        if (a.pinned && !b.pinned) return -1;
        if (!a.pinned && b.pinned) return 1;
        return b.id - a.id;
    });

    if (sortedChats.length === 0) {
        const emptyMessage = document.createElement("div");
        emptyMessage.className = "history-empty";
        emptyMessage.textContent = "No recent chats";
        historyList.appendChild(emptyMessage);
        return;
    }

    sortedChats.slice(0, 6).forEach(function (chat) {
        const chatRow = document.createElement("div");
        chatRow.className = "history-item-wrapper";
        chatRow.dataset.chatId = chat.id;

        const chatButton = document.createElement("button");
        chatButton.className = "history-item";
        chatButton.type = "button";

        if (chat.pinned) {
            const pinIndicator = document.createElement("span");
            pinIndicator.className = "history-pin-indicator";
            pinIndicator.textContent = "📌";
            chatButton.appendChild(pinIndicator);
        }

        const chatIcon = document.createElement("span");
        chatIcon.className = "history-chat-icon";
        chatIcon.textContent = "💬";

        const chatTitle = document.createElement("span");
        chatTitle.className = "history-chat-title";
        chatTitle.textContent = chat.title;

        chatButton.appendChild(chatIcon);
        chatButton.appendChild(chatTitle);

        const menuButton = document.createElement("button");
        menuButton.className = "history-menu-button";
        menuButton.type = "button";
        menuButton.textContent = "⋮";
        menuButton.title = "Chat options";

        const menu = document.createElement("div");
        menu.className = "history-menu";

        const pinButton = document.createElement("button");
        pinButton.className = "history-menu-item";
        pinButton.type = "button";
        pinButton.textContent = chat.pinned ? "📌 Unpin" : "📌 Pin";

        const deleteButton = document.createElement("button");
        deleteButton.className = "history-menu-item delete-item";
        deleteButton.type = "button";
        deleteButton.textContent = "🗑 Delete";

        menu.appendChild(pinButton);
        menu.appendChild(deleteButton);

        chatRow.appendChild(chatButton);
        chatRow.appendChild(menuButton);
        chatRow.appendChild(menu);

        historyList.appendChild(chatRow);

        menuButton.addEventListener("click", function (event) {
            event.stopPropagation();
            document.querySelectorAll(".history-menu.open").forEach(otherMenu => {
                if (otherMenu !== menu) otherMenu.classList.remove("open");
            });
            menu.classList.toggle("open");
        });

        pinButton.addEventListener("click", async function (event) {
            event.stopPropagation();
            chat.pinned = !chat.pinned;
            saveRecentChats();
            renderRecentChats();
            if (chat.serverId) {
                try {
                    await persistenceRequest(`/api/conversations/${chat.serverId}`, {
                        method: "PATCH",
                        body: JSON.stringify({ pinned: chat.pinned })
                    });
                } catch (error) {
                    console.warn("JARVIS could not save the pin state.", error);
                }
            }
        });

        deleteButton.addEventListener("click", function (event) {
            event.stopPropagation();
            menu.classList.remove("open");
            openDeleteModal(chatRow, chat.title);
        });

        chatButton.addEventListener("click", function (event) {
            event.stopPropagation();
            menu.classList.remove("open");
            loadRecentChat(chat.id);
        });
    });
}


// ============================================
// LOAD RECENT CHAT
// ============================================

function loadRecentChat(chatId) {
    if (!chatBody) return;

    const chat = recentChats.find(item => String(item.id) === String(chatId));
    if (!chat) return;

    currentChatId = chat.id;

    document.querySelectorAll(".history-menu.open").forEach(menu => menu.classList.remove("open"));

    if (!Array.isArray(chat.messages)) {
        chat.messages = [];
    }

    chatBody.innerHTML = "";

    if (chat.messages.length === 0) {
        chatBody.innerHTML = initialChatHTML;
        refreshSuggestionCards();
        currentSuggestionSet = 0;
        chatBody.scrollTop = 0;
    } else {
        chat.messages.forEach(savedMessage => {
            addMessage(savedMessage.sender, savedMessage.message, savedMessage.type);
        });
        chatBody.scrollTop = chatBody.scrollHeight;
    }

    if (promptBox) {
        promptBox.value = "";
        promptBox.style.height = "36px";
        promptBox.style.overflowY = "hidden";
        promptBox.focus();
    }

    saveRecentChats();
}


// ============================================
// CLOSE HISTORY MENUS
// ============================================

document.addEventListener("click", function () {
    document.querySelectorAll(".history-menu.open").forEach(menu => menu.classList.remove("open"));
});


// ============================================
// ATTACHMENT PROCESSING & PREVIEW LOGIC
// ============================================

const MAX_ATTACHMENT_BYTES = 6 * 1024 * 1024;
const ALLOWED_IMAGE_TYPES = new Set(["image/jpeg", "image/png", "image/webp", "image/gif"]);
const MAX_TEXT_ATTACHMENT_CHARS = 120000;

function processSelectedFile(file) {
    if (!file) return;

    if (file.size > MAX_ATTACHMENT_BYTES) {
        alert("Please choose a file smaller than 6 MB.");
        return;
    }

    const isImage = file.type.startsWith("image/");
    if (isImage && !ALLOWED_IMAGE_TYPES.has(file.type.toLowerCase())) {
        alert("This image type is not supported. Use JPG, PNG, WEBP, or GIF.");
        return;
    }

    const reader = new FileReader();

    reader.onload = function (event) {
        currentAttachment = {
            file: file,
            data: event.target.result,
            isImage: isImage
        };
        showAttachmentPreview();
    };

    if (isImage) {
        reader.readAsDataURL(file);
    } else {
        reader.readAsText(file.slice(0, MAX_TEXT_ATTACHMENT_CHARS * 4));
    }
}

function showAttachmentPreview() {
    if (!currentAttachment || !attachmentPreview) return;

    attachmentPreview.style.display = "flex";
    attachmentPreview.replaceChildren();

    if (currentAttachment.isImage) {
        const image = document.createElement("img");
        image.src = currentAttachment.data;
        image.alt = "Attachment preview";
        attachmentPreview.appendChild(image);
    } else {
        const icon = document.createElement("span");
        icon.className = "file-icon";
        icon.textContent = "📄";
        attachmentPreview.appendChild(icon);
    }

    const fileInfo = document.createElement("div");
    fileInfo.className = "file-info";
    fileInfo.textContent = currentAttachment.file.name || "Attachment";
    attachmentPreview.appendChild(fileInfo);

    const removeButton = document.createElement("button");
    removeButton.className = "remove-attachment-btn";
    removeButton.type = "button";
    removeButton.setAttribute("aria-label", "Remove attachment");
    removeButton.textContent = "×";
    removeButton.addEventListener("click", window.removeAttachment);
    attachmentPreview.appendChild(removeButton);
}

window.removeAttachment = function () {
    currentAttachment = null;
    if (attachmentPreview) {
        attachmentPreview.style.display = "none";
        attachmentPreview.innerHTML = "";
    }
    if (photoInput) photoInput.value = "";
    if (cameraInput) cameraInput.value = "";
    if (fileInput) fileInput.value = "";
};


// ============================================
// SEND QUESTION TO FLASK
// ============================================

async function askJARVIS() {
    if (!promptBox) return;

    const rawQuestion = promptBox.value.trim();

    // Prevent sending empty prompts if no attachment is selected
    if (rawQuestion === "" && !currentAttachment) {
        return;
    }

    // Determine recent chat title anchor
    const displayQuestion = rawQuestion !== "" ? rawQuestion : `Attached file: ${currentAttachment.file.name}`;
    
    // ========================================================
    // ONLY CREATE A NEW CHAT IF WE ARE ON THE WELCOME SCREEN
    // ========================================================
    if (currentChatId === null) {
        const activeChat = addRecentChat(displayQuestion);
        if (!activeChat) return;
        hideWelcomeContent();
    }

    const activeChat = recentChats.find(chat => String(chat.id) === String(currentChatId));
    await ensureServerConversation(activeChat);

    // Build user UI message text
    let userMsgDisplay = rawQuestion;
    if (currentAttachment) {
        if (userMsgDisplay !== "") {
            userMsgDisplay += `\n📎 [Attachment: ${currentAttachment.file.name}]`;
        } else {
            userMsgDisplay = `📎 [Attachment: ${currentAttachment.file.name}]`;
        }
    }

    addMessage("You", userMsgDisplay, "user-message");
    saveMessageToCurrentChat("You", userMsgDisplay, "user-message");
    window.JARVISSounds?.send();

    promptBox.value = "";
    promptBox.style.height = "36px";
    promptBox.style.overflowY = "hidden";

    if (askButton) askButton.disabled = true;

    const thinkingMessage = addMessage("JARVIS", "Thinking...", "assistant-message");
    thinkingMessage.classList.add("thinking");
    thinkingMessage.setAttribute("aria-live", "polite");
    const thinkingText = thinkingMessage.querySelector(".message-content p");
    if (thinkingText) {
        thinkingText.innerHTML = 'Thinking<span class="thinking-dots" aria-hidden="true"><span></span><span></span><span></span></span>';
    }
    if (composerStatus) composerStatus.textContent = "JARVIS is thinking…";

    // Get settings
    let currentSettings = {};
    try {
        const rawSettings = localStorage.getItem("jarvisSettings");
        currentSettings = rawSettings ? JSON.parse(rawSettings) : {};
    } catch (error) {
        console.warn("JARVIS settings could not be read before sending.", error);
    }
    const useContext = currentSettings.useContext !== false;
    const responseStyle = currentSettings.responseStyle || "balanced";
    const confirmActions = currentSettings.confirmActions !== false;

    let historyToSend = [];
    if (useContext && currentChatId) {
        const activeChatForHistory = recentChats.find(chat => String(chat.id) === String(currentChatId));
        if (activeChatForHistory && activeChatForHistory.messages) {
            // Send everything except the very last message (which is the one we just typed)
            const previousMessages = activeChatForHistory.messages.slice(0, -1);
            historyToSend = previousMessages.map(msg => ({
                role: msg.sender === "You" ? "user" : "assistant",
                text: msg.message
            }));
        }
    }

    // Prepare Question & Attachment payload
    let finalQuestion = rawQuestion;
    const savedPersona = getExplorePersona();
    if (savedPersona.instruction && savedPersona.name !== "Balanced Assistant") {
        finalQuestion = `[Persona: ${savedPersona.name}]\n${savedPersona.instruction}\n\nUser request: ${rawQuestion}`;
    }
    let imageToSend = null;

    if (currentAttachment) {
        if (currentAttachment.isImage) {
            imageToSend = currentAttachment.data;
        } else {
            const fileContents = String(currentAttachment.data || "").slice(0, MAX_TEXT_ATTACHMENT_CHARS);
            finalQuestion += `\n\n--- FILE CONTENTS: ${currentAttachment.file.name} ---\n${fileContents}`;
        }
    }

    try {
        const response = await fetch("/ask", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                question: finalQuestion,
                history: historyToSend,
                responseStyle: responseStyle,
                confirmActions: confirmActions,
                attachment: imageToSend,
                conversationId: activeChat?.serverId || null,
                saveHistory: currentSettings.saveHistory !== false && !isTemporaryChat
            })
        });

        const data = await response.json();

        // Clear preview after request finishes
        removeAttachment();
        thinkingMessage.remove();

        if (!response.ok) {
            const errorMessage = data.error ? data.error : "Sorry, something went wrong.";
            const fullErrorMessage = "⚠️ " + errorMessage;
            addMessage("JARVIS", fullErrorMessage, "assistant-message");
            saveMessageToCurrentChat("JARVIS", fullErrorMessage, "assistant-message");
        } else {
            let answer = data.response || data.answer || data.message || data.text;
            if (!answer) {
                answer = "JARVIS received an empty response.";
            }

            addMessage("JARVIS", answer, "assistant-message");
            saveMessageToCurrentChat("JARVIS", answer, "assistant-message");
            window.JARVISSounds?.receive();
        }

    } catch (error) {
        removeAttachment();
        thinkingMessage.remove();
        const connectionError = "❌ Unable to connect to the server. Please check that Flask is running.";
        addMessage("JARVIS", connectionError, "assistant-message");
        saveMessageToCurrentChat("JARVIS", connectionError, "assistant-message");
        console.error("JARVIS ERROR:", error);
    }

    if (askButton) askButton.disabled = false;
    if (composerStatus) composerStatus.textContent = isTemporaryChat ? "Temporary Chat · not saved" : "Ready";
    promptBox.focus();
}


// ============================================
// SEND BUTTON & ENTER KEY LISTENERS
// ============================================

if (askButton) {
    askButton.addEventListener("click", askJARVIS);
}

initializeVoiceInput();

if (promptBox) {
    promptBox.addEventListener("keydown", function (event) {
        if (event.key === "Enter" && !event.shiftKey) {
            const currentSettings = JSON.parse(localStorage.getItem("jarvisSettings") || "{}");
            const enterToSend = currentSettings.enterToSend !== false;

            if (enterToSend) {
                event.preventDefault();
                askJARVIS();
            }
        }
    });

    promptBox.addEventListener("input", function () {
        promptBox.style.height = "auto";
        const newHeight = Math.min(promptBox.scrollHeight, 150);
        promptBox.style.height = newHeight + "px";
        promptBox.style.overflowY = promptBox.scrollHeight > 150 ? "auto" : "hidden";
    });
}


// ============================================
// SUGGESTION SETS
// ============================================

const suggestionSets = [
    [
        { icon: "🧠", title: "Explain AI simply", prompt: "Explain artificial intelligence in simple words" },
        { icon: "💻", title: "Learn Python", prompt: "Teach me Python programming from beginner level" },
        { icon: "💡", title: "Get project ideas", prompt: "Give me some interesting project ideas for a beginner programmer" }
    ],
    [
        { icon: "🐍", title: "Python practice", prompt: "Give me some Python programming practice questions" },
        { icon: "🌐", title: "Learn web development", prompt: "Teach me web development from beginner level" },
        { icon: "🚀", title: "Build a project", prompt: "Give me a useful project idea I can build" }
    ],
    [
        { icon: "📚", title: "Study smarter", prompt: "Give me effective study techniques for students" },
        { icon: "🧮", title: "Solve a problem", prompt: "Help me solve a difficult programming problem" },
        { icon: "🤖", title: "Learn about AI", prompt: "Explain how modern AI systems work" }
    ],
    [
        { icon: "⚡", title: "Boost productivity", prompt: "Give me practical ways to improve my productivity" },
        { icon: "💻", title: "Debug my code", prompt: "Help me understand how to debug Python code" },
        { icon: "🎯", title: "Set a goal", prompt: "Help me create a realistic learning goal" }
    ],
    [
        { icon: "🔐", title: "Learn cybersecurity", prompt: "Explain cybersecurity concepts for a beginner" },
        { icon: "🗄️", title: "Learn databases", prompt: "Teach me databases and SQL from beginner level" },
        { icon: "☁️", title: "Learn cloud computing", prompt: "Explain cloud computing in simple terms" }
    ],
    [
        { icon: "🧩", title: "Solve puzzles", prompt: "Give me an interesting logic puzzle" },
        { icon: "📝", title: "Improve my writing", prompt: "Help me improve my writing skills" },
        { icon: "💡", title: "Give me an idea", prompt: "Give me a creative idea for a software project" }
    ]
];

let currentSuggestionSet = 0;

function refreshSuggestionCards() {
    suggestionCards = document.querySelectorAll(".suggestion-card");
}

function changeSuggestionCards() {
    refreshSuggestionCards();
    if (suggestionCards.length < 3) return;

    currentSuggestionSet++;
    if (currentSuggestionSet >= suggestionSets.length) {
        currentSuggestionSet = 0;
    }

    const currentSet = suggestionSets[currentSuggestionSet];
    suggestionCards.forEach(card => card.classList.add("changing"));

    setTimeout(() => {
        refreshSuggestionCards();
        suggestionCards.forEach((card, index) => {
            const suggestion = currentSet[index];
            if (!suggestion) return;

            const icon = card.querySelector(".suggestion-icon");
            const text = card.querySelector("span:last-child");

            if (icon) icon.textContent = suggestion.icon;
            if (text) text.textContent = suggestion.title;

            card.setAttribute("data-prompt", suggestion.prompt);
            card.classList.remove("changing");
        });
    }, 300);
}

if (chatBody) {
    chatBody.addEventListener("click", function (event) {
        const card = event.target.closest(".suggestion-card");
        if (!card) return;

        const question = card.getAttribute("data-prompt");
        if (!question) return;

        promptBox.value = question;
        promptBox.style.height = "auto";
        promptBox.style.height = Math.min(promptBox.scrollHeight, 150) + "px";
        promptBox.style.overflowY = promptBox.scrollHeight > 150 ? "auto" : "hidden";

        askJARVIS();
    });
}

if (suggestionCards.length >= 3) {
    setInterval(changeSuggestionCards, 2500);
}


// ============================================
// WELCOME CONTENT VISIBILITY
// ============================================

function hideWelcomeContent() {
    if (!chatBody) return;

    chatBody.querySelectorAll(".welcome-section, .suggestions").forEach(element => {
        element.classList.add("conversation-started");
    });
}

// ============================================
// RESTORE WELCOME SCREEN & NEW CHAT
// ============================================

function restoreWelcomeScreen() {
    if (!chatBody) return;

    setWorkspaceMode("chat");
    chatBody.innerHTML = initialChatHTML;
    currentChatId = null;
    currentSuggestionSet = 0;
    refreshSuggestionCards();
    chatBody.scrollTop = 0;

    if (promptBox) {
        promptBox.value = "";
        promptBox.style.height = "36px";
        promptBox.style.overflowY = "hidden";
        promptBox.focus();
    }

    applyAllSettingsToMainPage();
    initializeExploreAI();
}

if (newChatButton) {
    newChatButton.addEventListener("click", () => {
        restoreWelcomeScreen();
        setExploreWorkspaceVisible(false);
    });
}

initializeExploreAI();


// ============================================
// SIDEBAR TOGGLE
// ============================================

if (sidebarToggle && appContainer) {
    appContainer.classList.add("sidebar-closed");
    sidebarToggle.addEventListener("click", function () {
        appContainer.classList.toggle("sidebar-closed");
    });
}


// ============================================
// ATTACHMENT & LIVE WEBCAM LOGIC
// ============================================

if (attachButton && attachmentMenu) {
    attachButton.addEventListener("click", function (event) {
        event.stopPropagation();
        attachmentMenu.classList.toggle("show");
        attachButton.classList.toggle("active");
    });
}

// Upload Photo
if (photoOption && photoInput) {
    photoOption.addEventListener("click", function () {
        photoInput.click();
        attachmentMenu.classList.remove("show");
        if (attachButton) attachButton.classList.remove("active");
    });
    photoInput.addEventListener("change", function () {
        if (this.files.length) processSelectedFile(this.files[0]);
    });
}

// Upload File
if (fileOption && fileInput) {
    fileOption.addEventListener("click", function () {
        fileInput.click();
        attachmentMenu.classList.remove("show");
        if (attachButton) attachButton.classList.remove("active");
    });
    fileInput.addEventListener("change", function () {
        if (this.files.length) processSelectedFile(this.files[0]);
    });
}

// Live Webcam logic (Replaces normal file upload for Camera Option)
if (cameraOption && cameraModal && cameraStream) {
    cameraOption.addEventListener("click", async function () {
        
        // 1. Close the menu
        attachmentMenu.classList.remove("show");
        if (attachButton) attachButton.classList.remove("active");

        try {
            // 2. Ask browser for webcam permission & start streaming
            const stream = await navigator.mediaDevices.getUserMedia({ video: true });
            cameraStream.srcObject = stream;
            liveVideoTrack = stream.getTracks()[0]; // Save track to turn off light later
            
            // 3. Show the modal
            cameraModal.classList.add("show");
        } catch (error) {
            console.error("Camera access denied or unavailable.", error);
            alert("JARVIS needs camera permissions to take a photo, or no camera was found.");
            // Fallback to normal file explorer if they block or lack camera
            if (cameraInput) cameraInput.click(); 
        }
    });
}

// Function to stop webcam
function stopCamera() {
    if (liveVideoTrack) {
        liveVideoTrack.stop();
        liveVideoTrack = null;
    }
    if (cameraModal) cameraModal.classList.remove("show");
}

// Close Camera Button
if (closeCameraButton) {
    closeCameraButton.addEventListener("click", stopCamera);
}

// Capture Photo Button
if (capturePhotoButton && cameraCanvas) {
    capturePhotoButton.addEventListener("click", function () {
        if (!cameraStream.videoWidth) return;

        // Set canvas size to match video
        const context = cameraCanvas.getContext("2d");
        cameraCanvas.width = cameraStream.videoWidth;
        cameraCanvas.height = cameraStream.videoHeight;

        // Draw video frame to canvas
        context.drawImage(cameraStream, 0, 0, cameraCanvas.width, cameraCanvas.height);

        // Convert to Base64
        const capturedImageData = cameraCanvas.toDataURL("image/png");

        // Send to JARVIS attachment preview
        currentAttachment = {
            file: { name: "Webcam_Capture.png" },
            data: capturedImageData,
            isImage: true
        };
        
        showAttachmentPreview();
        stopCamera(); 
    });
}

// Close menu if clicking outside
document.addEventListener("click", function (event) {
    if (
        attachmentMenu &&
        attachButton &&
        !attachmentMenu.contains(event.target) &&
        !attachButton.contains(event.target)
    ) {
        attachmentMenu.classList.remove("show");
        attachButton.classList.remove("active");
    }
});


// ============================================
// EXPLORE AI WORKSPACE
// ============================================

function getExplorePersona() {
    try {
        const saved = JSON.parse(localStorage.getItem("jarvisExplorePersona") || "null");
        if (saved && saved.name && saved.instruction) return saved;
    } catch (error) {
        console.warn("Explore AI persona could not be loaded.", error);
    }
    return { name: "Balanced Assistant", instruction: "Be helpful, clear, and balanced." };
}

function setWorkspaceMode(mode = "chat") {
    const body = document.body;
    const chatBodyElement = document.getElementById("chatBody");
    body.classList.remove("workspace-chat", "workspace-explore", "workspace-history");
    body.classList.add(`workspace-${mode}`);
    if (chatBodyElement) {
        chatBodyElement.scrollTop = 0;
    }
}

function setExploreWorkspaceVisible(visible) {
    const workspace = document.getElementById("exploreWorkspace");
    if (!workspace) return;
    workspace.hidden = !visible;
    if (visible) {
        setWorkspaceMode("explore");
        document.querySelector(".welcome-section")?.classList.add("conversation-started");
        document.querySelector(".suggestions")?.classList.add("conversation-started");
    } else if (!document.getElementById("historyArchiveWorkspace")?.hidden) {
        setWorkspaceMode("history");
    } else {
        setWorkspaceMode("chat");
    }
}

function initializeExploreAI() {
    const savedPersona = getExplorePersona();
    const personaName = document.getElementById("activePersonaName");
    const personaOptions = document.querySelectorAll(".persona-option");
    const workspace = document.getElementById("exploreWorkspace");
    const imageAnalyzer = document.getElementById("exploreImageAnalyzer");
    personaOptions.forEach(option => {
        const isActive = option.dataset.persona === savedPersona.name;
        option.classList.toggle("active", isActive);
        option.setAttribute("aria-pressed", String(isActive));
    });
    if (personaName) personaName.textContent = savedPersona.name;

    personaOptions.forEach(option => {
        option.addEventListener("click", () => {
            const persona = {
                name: option.dataset.persona || "Balanced Assistant",
                instruction: option.dataset.personaInstruction || "Be helpful, clear, and balanced."
            };
            localStorage.setItem("jarvisExplorePersona", JSON.stringify(persona));
            personaOptions.forEach(item => {
                const active = item === option;
                item.classList.toggle("active", active);
                item.setAttribute("aria-pressed", String(active));
            });
            if (personaName) personaName.textContent = persona.name;
            composerStatus && (composerStatus.textContent = `${persona.name} selected`);
        });
    });

    workspace?.addEventListener("click", event => {
        const promptCard = event.target.closest(".explore-prompt-card, .explore-tool-card[data-prompt]");
        if (!promptCard || !promptBox) return;
        promptBox.value = promptCard.dataset.prompt || "";
        promptBox.dispatchEvent(new Event("input", { bubbles: true }));
        setExploreWorkspaceVisible(false);
        askJARVIS();
    });

    imageAnalyzer?.addEventListener("click", () => {
        setExploreWorkspaceVisible(false);
        photoOption?.click();
    });
}

// ============================================
// DASHBOARD NAVIGATION
// ============================================

const dashboardNavigationItems = document.querySelectorAll(".sidebar-navigation .sidebar-item");

function setDashboardNavigationActive(activeItem) {
    dashboardNavigationItems.forEach(item => item.classList.toggle("active", item === activeItem));
}

if (dashboardNavigationItems.length > 0) {
    dashboardNavigationItems.forEach((item, index) => {
        item.addEventListener("click", function () {
            setDashboardNavigationActive(item);

            if (index === 0) {
                // Chat: return to the active conversation or welcome view.
                closeHistoryArchive();
                setExploreWorkspaceVisible(false);
                return;
            }

            if (index === 1) {
                // Explore AI: open the dedicated prompt and persona workspace.
                closeHistoryArchive();
                if (currentChatId === null) restoreWelcomeScreen();
                setExploreWorkspaceVisible(true);
                return;
            }

            if (index === 2) {
                // History: open the full archive workspace.
                if (appContainer?.classList.contains("sidebar-closed")) {
                    appContainer.classList.remove("sidebar-closed");
                }
                openHistoryArchive();
            }
        });
    });
}

// ============================================
// SETTINGS BUTTON
// ============================================

const settingsButton = document.getElementById("settingsButton");

if (settingsButton) {
    settingsButton.addEventListener("click", function () {
        window.location.href = "/settings";
    });
}


// ============================================
// TEMPORARY CHAT BUTTON SYNC
// ============================================

const tempChatToggle = document.getElementById("tempChatToggle");
const tempChatBadge = document.getElementById("tempChatBadge");

if (tempChatToggle) {
    tempChatToggle.addEventListener("click", function () {
        isTemporaryChat = !isTemporaryChat;

        if (isTemporaryChat) {
            // Start a clean, in-memory conversation. Do not reuse a persisted
            // chat and do not let this session become history when the toggle
            // is turned off later.
            restoreWelcomeScreen();
            tempChatToggle.innerHTML = '<span class="plus-icon" aria-hidden="true">👻</span> Temp Chat: ON';
            tempChatToggle.style.background = "#382126";
            if (tempChatBadge) tempChatBadge.style.display = "inline-block";
        } else {
            // Discard the in-memory temporary conversation before returning to
            // normal mode. Persisted history remains untouched.
            restoreWelcomeScreen();
            tempChatToggle.innerHTML = '<span class="plus-icon" aria-hidden="true">👻</span> Temp Chat: OFF';
            tempChatToggle.style.background = "#1a1622";
            if (tempChatBadge) tempChatBadge.style.display = "none";
        }
    });
}


// ============================================
// APPLY ALL SAVED SETTINGS TO MAIN PAGE
// ============================================

function applyAllSettingsToMainPage() {
    let currentSettings = {};
    try {
        const rawSettings = localStorage.getItem("jarvisSettings");
        currentSettings = rawSettings ? JSON.parse(rawSettings) : {};
    } catch (error) {
        console.warn("JARVIS settings could not be applied.", error);
    }

    // 1. Theme
const theme = currentSettings.theme || "dark";
    document.body.classList.remove("dark-theme", "light-theme", "blue-theme", "system-theme", "wallpaper-theme");

    if (theme === "dark") {
        document.body.classList.add("dark-theme");
    } else if (theme === "light") {
        document.body.classList.add("light-theme");
    } else if (theme === "navy") {
        document.body.classList.add("blue-theme");
    } else if (theme === "system") {
        document.body.classList.add("system-theme");
    } else if (theme === "wallpaper") {
        document.body.classList.add("wallpaper-theme");
    }

    // 2. Compact Mode & Animations
    document.body.classList.toggle("compact-mode", currentSettings.compactMode === true);
    document.body.classList.toggle("no-animations", currentSettings.animationsEnabled === false);

    // 3. Show/Hide Suggestions
    const suggestionsContainer = document.querySelector(".suggestions");
    if (suggestionsContainer) {
        if (currentSettings.showSuggestions === false) {
            suggestionsContainer.style.display = "none";
        } else {
            suggestionsContainer.style.display = "grid";
        }
    }

    // 4. Attachments Menu Settings
    if (attachButton) {
        if (currentSettings.attachmentsEnabled === false) {
            attachButton.style.display = "none";
        } else {
            attachButton.style.display = "";
        }
    }

    if (currentSettings.imageAttachments === false) {
        if (photoOption) photoOption.style.display = "none";
        if (cameraOption) cameraOption.style.display = "none";
    } else {
        if (photoOption) photoOption.style.display = "";
        if (cameraOption) cameraOption.style.display = "";
    }

    if (typeof window.configureJARVISWakeWord === "function") {
        window.configureJARVISWakeWord();
    }
}


// ============================================
// INITIAL LOAD (RUNS WHEN PAGE OPENS)
// ============================================

applyAllSettingsToMainPage();
limitRecentChats();
saveRecentChats();
renderRecentChats();
refreshSuggestionCards();
loadAuthenticatedPersistence();

if (promptBox) {
    promptBox.focus();
}

// Sync across pages and tabs instantly when settings change
window.addEventListener("storage", function (event) {
    if (event.key === "jarvisSettings") {
        applyAllSettingsToMainPage();
    }

    if (event.key === "jarvisRecentChats" && !event.newValue) {
        recentChats = [];
        currentChatId = null;
        renderRecentChats();
        restoreWelcomeScreen();
    }
});
window.addEventListener("jarvisSettingsChanged", event => {
    const changedSettings = event.detail || {};
        if (voiceInputButton) {
        const enabled = changedSettings.speechRecognitionEnabled !== false;
        voiceInputButton.disabled = false;
        voiceInputButton.title = enabled ? "Voice input" : "Enable speech recognition in Settings";
        if (!enabled && composerStatus) composerStatus.textContent = "Speech recognition is disabled in Settings";
    }

    if (changedSettings.speechRecognitionEnabled !== false && typeof window.configureJARVISWakeWord === "function") {
        window.configureJARVISWakeWord();
    }
});

// ============================================
// RANDOM GEN-Z WELCOME GREETING
// ============================================
(function setRandomWelcomeGreeting() {
    const greetings = [
        "Yo, what's good?",
        "What's the vibe today?",
        "Hey, what are we cooking up?",
        "Yo—what can we build today?",
        "What's on your mind?",
        "Ready when you are. What's the move?",
        "Sup? Let's make something happen.",
        "Need a hand? Say less.",
        "What's the mission today?",
        "Let's get into it—what do you need?"
    ];

    const applyGreeting = () => {
        const greeting = document.getElementById("welcomeGreeting");
        if (!greeting) return;
        const randomIndex = Math.floor(Math.random() * greetings.length);
        greeting.textContent = greetings[randomIndex];
    };

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", applyGreeting, { once: true });
    } else {
        applyGreeting();
    }
})();


// ============================================
// FULL HISTORY ARCHIVE
// ============================================

const historyArchiveState = { search: "", filter: "all", selected: new Set() };

function historyWorkspaceElements() {
    return {
        workspace: document.getElementById("historyArchiveWorkspace"),
        list: document.getElementById("historyArchiveList"),
        empty: document.getElementById("historyArchiveEmpty"),
        summary: document.getElementById("historyArchiveSummary"),
        search: document.getElementById("historySearchInput"),
        selectAll: document.getElementById("historySelectAllButton"),
        exportSelected: document.getElementById("historyExportSelectedButton"),
        deleteSelected: document.getElementById("historyDeleteSelectedButton"),
        back: document.getElementById("historyArchiveBackButton")
    };
}

function archiveDate(value) {
    if (!value) return "Unknown date";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "Unknown date";
    return date.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

function archiveSearchText(chat) {
    return `${chat.title || "New Chat"} ${(chat.messages || []).map(message => message.message || "").join(" ")}`.toLowerCase();
}

function archiveFilteredChats() {
    const query = historyArchiveState.search.trim().toLowerCase();
    return [...recentChats]
        .filter(chat => historyArchiveState.filter !== "pinned" || chat.pinned)
        .filter(chat => !query || archiveSearchText(chat).includes(query))
        .sort((a, b) => {
            if (a.pinned && !b.pinned) return -1;
            if (!a.pinned && b.pinned) return 1;
            return (b.updatedAt || b.id || 0) > (a.updatedAt || a.id || 0) ? 1 : -1;
        });
}

function updateArchiveToolbar(visibleChats) {
    const { summary, selectAll, exportSelected, deleteSelected } = historyWorkspaceElements();
    const selectedVisible = visibleChats.filter(chat => historyArchiveState.selected.has(String(chat.id)));
    const selectedCount = historyArchiveState.selected.size;
    if (summary) {
        summary.textContent = `${visibleChats.length} conversation${visibleChats.length === 1 ? "" : "s"} shown · ${selectedCount} selected`;
    }
    if (selectAll) {
        selectAll.textContent = visibleChats.length > 0 && visibleChats.every(chat => historyArchiveState.selected.has(String(chat.id))) ? "Clear selection" : "Select all";
    }
    if (exportSelected) exportSelected.disabled = selectedCount === 0;
    if (deleteSelected) deleteSelected.disabled = selectedCount === 0;
    return selectedVisible;
}

function renderHistoryArchive() {
    const { list, empty, search } = historyWorkspaceElements();
    if (!list || !empty) return;
    if (search && search.value !== historyArchiveState.search) search.value = historyArchiveState.search;
    const visibleChats = archiveFilteredChats();
    historyArchiveState.selected = new Set([...historyArchiveState.selected].filter(id => recentChats.some(chat => String(chat.id) === id)));
    list.innerHTML = "";
    empty.hidden = visibleChats.length > 0;

    visibleChats.forEach(chat => {
        const card = document.createElement("article");
        card.className = "history-archive-card";
        card.dataset.chatId = chat.id;
        const messages = chat.messages || [];
        const preview = messages.length ? messages[messages.length - 1].message : "No messages yet";
        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.className = "history-archive-checkbox";
        checkbox.checked = historyArchiveState.selected.has(String(chat.id));
        checkbox.setAttribute("aria-label", `Select ${chat.title || "conversation"}`);
        checkbox.addEventListener("change", () => {
            const id = String(chat.id);
            if (checkbox.checked) historyArchiveState.selected.add(id);
            else historyArchiveState.selected.delete(id);
            renderHistoryArchive();
        });

        const content = document.createElement("div");
        content.className = "history-archive-card-content";
        const title = document.createElement("h3");
        title.textContent = chat.title || "New Chat";
        const meta = document.createElement("div");
        meta.className = "history-archive-card-meta";
        meta.textContent = `${messages.length} message${messages.length === 1 ? "" : "s"}${chat.updatedAt ? ` · ${archiveDate(chat.updatedAt)}` : ""}`;
        const excerpt = document.createElement("p");
        excerpt.textContent = preview.length > 180 ? `${preview.slice(0, 180)}…` : preview;
        content.append(title, meta, excerpt);

        const actions = document.createElement("div");
        actions.className = "history-archive-card-actions";
        const openButton = document.createElement("button");
        openButton.type = "button";
        openButton.className = "archive-card-open";
        openButton.textContent = "Open";
        openButton.addEventListener("click", () => {
            historyArchiveState.selected.clear();
            loadRecentChat(chat.id);
            setDashboardNavigationActive(document.querySelectorAll(".sidebar-navigation .sidebar-item")[0]);
        });
        const pinButton = document.createElement("button");
        pinButton.type = "button";
        pinButton.className = "archive-card-icon";
        pinButton.title = chat.pinned ? "Unpin conversation" : "Pin conversation";
        pinButton.textContent = chat.pinned ? "★" : "☆";
        pinButton.addEventListener("click", async () => {
            chat.pinned = !chat.pinned;
            saveRecentChats();
            renderRecentChats();
            renderHistoryArchive();
            if (chat.serverId) {
                try {
                    await persistenceRequest(`/api/conversations/${chat.serverId}`, {
                        method: "PATCH",
                        body: JSON.stringify({ pinned: chat.pinned })
                    });
                } catch (error) {
                    console.warn("JARVIS could not save the pin state.", error);
                }
            }
        });
        actions.append(openButton, pinButton);
        card.append(checkbox, content, actions);
        list.appendChild(card);
    });
    updateArchiveToolbar(visibleChats);
}

function openHistoryArchive() {
    if (!chatBody) return;
    chatBody.innerHTML = initialChatHTML;
    const { workspace } = historyWorkspaceElements();
    document.querySelector(".welcome-section")?.classList.add("conversation-started");
    document.querySelector(".explore-workspace")?.setAttribute("hidden", "hidden");
    if (workspace) workspace.hidden = false;
    setWorkspaceMode("history");
    historyArchiveState.selected.clear();
    bindHistoryArchiveControls();
    renderHistoryArchive();
}

function closeHistoryArchive() {
    const { workspace } = historyWorkspaceElements();
    if (workspace) workspace.hidden = true;
    setWorkspaceMode("chat");
    if (currentChatId !== null) loadRecentChat(currentChatId);
    else restoreWelcomeScreen();
}

function downloadHistoryMarkdown(chats) {
    const markdown = chats.map(chat => {
        const lines = [`# ${chat.title || "New Chat"}`, "", `_${archiveDate(chat.updatedAt)}_`, ""];
        (chat.messages || []).forEach(message => {
            lines.push(`## ${message.sender || (message.type === "user-message" ? "You" : "JARVIS")}`, "", message.message || "", "");
        });
        return lines.join("\n");
    }).join("\n---\n\n");
    const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `jarvis-history-${new Date().toISOString().slice(0, 10)}.md`;
    anchor.click();
    URL.revokeObjectURL(url);
}

function bindHistoryArchiveControls() {
    const { search, selectAll, exportSelected, deleteSelected, back } = historyWorkspaceElements();
    search?.addEventListener("input", () => {
        historyArchiveState.search = search.value;
        renderHistoryArchive();
    });
    document.querySelectorAll("[data-history-filter]").forEach(button => {
        button.addEventListener("click", () => {
            historyArchiveState.filter = button.dataset.historyFilter || "all";
            document.querySelectorAll("[data-history-filter]").forEach(item => item.classList.toggle("active", item === button));
            renderHistoryArchive();
        });
    });
    selectAll?.addEventListener("click", () => {
        const visibleChats = archiveFilteredChats();
        const allSelected = visibleChats.length > 0 && visibleChats.every(chat => historyArchiveState.selected.has(String(chat.id)));
        visibleChats.forEach(chat => {
            if (allSelected) historyArchiveState.selected.delete(String(chat.id));
            else historyArchiveState.selected.add(String(chat.id));
        });
        renderHistoryArchive();
    });
    exportSelected?.addEventListener("click", () => {
        downloadHistoryMarkdown(recentChats.filter(chat => historyArchiveState.selected.has(String(chat.id))));
    });
    deleteSelected?.addEventListener("click", async () => {
        const selected = recentChats.filter(chat => historyArchiveState.selected.has(String(chat.id)));
        if (!selected.length || !window.confirm(`Delete ${selected.length} selected conversation${selected.length === 1 ? "" : "s"}?`)) return;
        for (const chat of selected) {
            if (chat.serverId) {
                try { await persistenceRequest(`/api/conversations/${chat.serverId}`, { method: "DELETE" }); }
                catch (error) { console.warn("JARVIS could not delete an archived conversation.", error); }
            }
        }
        const ids = new Set(selected.map(chat => String(chat.id)));
        recentChats = recentChats.filter(chat => !ids.has(String(chat.id)));
        if (selected.some(chat => String(chat.id) === String(currentChatId))) currentChatId = null;
        historyArchiveState.selected.clear();
        saveRecentChats();
        renderRecentChats();
        renderHistoryArchive();
    });
    back?.addEventListener("click", closeHistoryArchive);
}

bindHistoryArchiveControls();
