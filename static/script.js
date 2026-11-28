/* JARVIS 2.0 — a small, dependency-free browser workspace. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const all = (query, root = document) => [...root.querySelectorAll(query)];
  const SETTINGS_KEY = 'jarvisWorkspaceV2';
  const PRESETS = {
    chatgpt: {name: 'ChatGPT', baseUrl: 'https://api.openai.com/v1', model: ''},
    openai: {name: 'OpenAI API', baseUrl: 'https://api.openai.com/v1', model: 'gpt-5.4-mini'},
    ollama: {name: 'Ollama', baseUrl: 'http://localhost:11434'},
    groq: {name: 'Groq', baseUrl: 'https://api.groq.com/openai/v1'},
    openrouter: {name: 'OpenRouter', baseUrl: 'https://openrouter.ai/api/v1'},
    gemini: {name: 'Gemini', baseUrl: 'https://generativelanguage.googleapis.com/v1beta/openai'},
    custom: {name: 'Custom API', baseUrl: ''}
  };
  const PERSONAS = {
    general: '',
    tutor: 'Be a patient study partner. Explain ideas clearly, use small examples, and help the student understand the reasoning.',
    coder: 'Be a careful coding partner. Explain your approach, state assumptions, and provide practical, readable examples. Never claim to have run code.',
    writer: 'Be a thoughtful writing partner. Preserve the user’s meaning and use clear, natural language.'
  };
  const state = {
    config: {provider: 'chatgpt', baseUrl: PRESETS.chatgpt.baseUrl, model: ''},
    profiles: {}, apiKeys: new Map(), providers: [], serverConfig: null,
    appearance: {wallpaper: 'aurora', dim: 45, blur: 0, accent: 'cyan'},
    messages: [], conversations: [], activeId: null, menuId: null,
    temporary: false, busy: false, controller: null, attachment: null,
    responseStyle: 'balanced', persona: 'general',
    connection: 'Not connected', loadEpoch: 0, modelsEpoch: 0, hasSavedConnection: false,
    recognition: null, listening: false, utterance: null, confirmResolve: null,
    modelsLoading: false,
    chatgpt: {status: null, busy: false, loading: false, epoch: 0, models: [], catalogAccountId: null}
  };

  function node(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function toast(message, kind = 'info') {
    const item = node('div', 'toast ' + kind, message);
    $('toastRegion').append(item);
    window.setTimeout(() => item.remove(), kind === 'error' ? 8000 : 4500);
  }

  function readSettings() {
    try {
      const saved = JSON.parse(localStorage.getItem(SETTINGS_KEY) || '{}');
      if (!saved || typeof saved !== 'object' || Array.isArray(saved)) return;
      if (saved.config && PRESETS[saved.config.provider]) {
        // A deliberately chosen provider remains chosen even before its first model is set.
        state.hasSavedConnection = true;
        state.config = {
          provider: saved.config.provider,
          baseUrl: saved.config.provider === 'chatgpt' ? PRESETS.chatgpt.baseUrl
            : String(saved.config.baseUrl || PRESETS[saved.config.provider].baseUrl),
          model: String(saved.config.model || '')
        };
      }
      if (saved.profiles && typeof saved.profiles === 'object') {
        for (const [key, value] of Object.entries(saved.profiles)) {
          if (PRESETS[key] && value && typeof value === 'object') {
            state.profiles[key] = {
              baseUrl: key === 'chatgpt' ? PRESETS.chatgpt.baseUrl : String(value.baseUrl || ''),
              model: String(value.model || ''),
              ...(key === 'chatgpt' && typeof value.accountId === 'string' ? {accountId: value.accountId} : {})
            };
          }
        }
      }
      const appearance = saved.appearance || {};
      if (['aurora', 'midnight', 'dusk', 'forest', 'plain', 'custom'].includes(appearance.wallpaper)) {
        state.appearance.wallpaper = appearance.wallpaper;
      }
      if (Number.isFinite(Number(appearance.dim))) state.appearance.dim = Math.min(90, Math.max(20, Number(appearance.dim)));
      if (Number.isFinite(Number(appearance.blur))) state.appearance.blur = Math.min(16, Math.max(0, Number(appearance.blur)));
      if (['cyan', 'violet', 'emerald'].includes(appearance.accent)) state.appearance.accent = appearance.accent;
      if (['balanced', 'concise', 'detailed'].includes(saved.responseStyle)) state.responseStyle = saved.responseStyle;
      if (Object.hasOwn(PERSONAS, saved.persona)) state.persona = saved.persona;
    } catch (_) { /* Storage is optional. The workspace still works without it. */ }
  }

  function saveSettings() {
    // Deliberately enumerate fields: credentials never enter persistent storage.
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify({
        config: {provider: state.config.provider, baseUrl: state.config.baseUrl, model: state.config.model},
        profiles: state.profiles, appearance: state.appearance,
        responseStyle: state.responseStyle, persona: state.persona
      }));
    } catch (_) { toast('Your browser could not save these preferences.', 'error'); }
  }

  async function requestJSON(url, options = {}) {
    const response = await fetch(url, {credentials: 'same-origin', cache: 'no-store', ...options});
    let data;
    try { data = await response.json(); }
    catch (_) { throw new Error('JARVIS could not read the server response. Refresh the page or check that the Python app is running.'); }
    if (!response.ok || data.success === false) {
      const error = new Error(data.error || data.message || 'The request could not be completed.');
      if (typeof data.canonicalUrl === 'string') error.canonicalUrl = data.canonicalUrl;
      if (typeof data.code === 'string') error.code = data.code;
      throw error;
    }
    return data;
  }

  function jsonOptions(method, data) {
    return {method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)};
  }

  function keySlot(provider, baseUrl) {
    return provider + '|' + baseUrl.trim().replace(/\/+$/, '');
  }

  function providerPayload(config = state.config, enteredKey) {
    // ChatGPT authorization is held by the local server, never the page or its storage.
    if (config.provider === 'chatgpt') {
      return {
        provider: 'chatgpt', baseUrl: PRESETS.chatgpt.baseUrl, model: config.model,
        accountId: config.accountId || state.chatgpt.status?.activeAccountId || state.profiles.chatgpt?.accountId || ''
      };
    }
    const apiKey = enteredKey === undefined
      ? (state.apiKeys.get(keySlot(config.provider, config.baseUrl)) || '')
      : enteredKey.trim();
    return {...config, ...(apiKey ? {apiKey} : {})};
  }

  function updateConnection() {
    const name = PRESETS[state.config.provider]?.name || 'AI provider';
    $('providerLabel').textContent = name;
    $('activeModelLabel').textContent = state.config.model || 'Choose a model';
    $('connectionState').textContent = state.connection;
    $('providerButton').title = name + (state.config.model ? ' · ' + state.config.model : ' · Configure connection');
    document.body.dataset.connected = String(state.connection === 'Connected');
    document.body.classList.toggle('connected', state.connection === 'Connected');
  }

  function openDialog(id) {
    const dialog = $(id);
    if (!dialog.open) dialog.showModal();
    closeSidebar();
  }

  function openConnections() {
    if (state.busy || state.chatgpt.busy) { toast('Finish the current request before changing connections.'); return; }
    $('providerSelect').value = state.config.provider;
    $('baseUrlInput').value = state.config.baseUrl;
    $('modelInput').value = state.config.model;
    $('apiKeyInput').value = state.config.provider === 'chatgpt' ? ''
      : state.apiKeys.get(keySlot(state.config.provider, state.config.baseUrl)) || '';
    $('modelList').replaceChildren();
    if (state.config.provider === 'chatgpt') fillModelList(state.chatgpt.models);
    setConnectionMessage('');
    updateKeyHelp();
    openDialog('connectionDialog');
    if (state.config.provider === 'chatgpt') loadChatGPTStatus();
  }

  function connectionFormConfig() {
    const provider = $('providerSelect').value;
    return {
      provider,
      baseUrl: provider === 'chatgpt' ? PRESETS.chatgpt.baseUrl
        : $('baseUrlInput').value.trim().replace(/\/+$/, ''),
      model: $('modelInput').value.trim()
    };
  }

  function setConnectionMessage(text, kind = '') {
    $('connectionMessage').textContent = text;
    $('connectionMessage').classList.toggle('error', kind === 'error');
    $('connectionMessage').classList.toggle('success', kind === 'success');
  }

  function showConnectionError(error) {
    setConnectionMessage(error.message || 'The connection could not be completed.', 'error');
    if (error.canonicalUrl) {
      try {
        const url = new URL(error.canonicalUrl);
        if (url.protocol === 'http:' && url.hostname === '127.0.0.1' && !url.username && !url.password) {
          const link = node('a', 'canonical-connection-link', 'Open local JARVIS to continue');
          link.href = url.href;
          $('connectionMessage').append(document.createTextNode(' '), link);
        }
      } catch (_) { /* A malformed recovery URL is never used. */ }
    }
  }

  function updateKeyHelp() {
    const provider = $('providerSelect').value;
    const local = provider === 'ollama';
    const chatgpt = provider === 'chatgpt';
    $('chatgptSection').hidden = !chatgpt;
    $('baseUrlField').hidden = chatgpt;
    $('baseUrlInput').disabled = chatgpt;
    $('apiKeyField').hidden = chatgpt;
    $('apiKeyInput').disabled = local || chatgpt;
    if (chatgpt) {
      $('baseUrlInput').value = PRESETS.chatgpt.baseUrl;
      $('apiKeyInput').value = '';
    }
    $('apiKeyInput').placeholder = local ? 'Not needed for local Ollama' : 'Paste your provider’s API key';
    $('keyHelp').textContent = local
      ? 'Local Ollama runs on your computer and does not need an API key.'
      : provider === 'openai'
        ? 'OpenAI API billing is separate from a ChatGPT subscription. Use your own API key; entered keys stay in this tab’s memory, or leave blank to use .env.'
        : 'Use a key from this provider. Entered keys stay in this tab’s memory; leave blank to use your .env configuration.';
    $('modelHelp').textContent = chatgpt
      ? 'Load the model catalog for the active ChatGPT account, then choose an available model.'
      : 'Choose a chat model available to your provider or installed in Ollama.';
    $('modelInput').placeholder = chatgpt ? 'Sign in, then load available models' : 'Load models, or enter a model ID';
    renderChatGPTStatus();
  }

  function renderChatGPTStatus() {
    const status = state.chatgpt.status;
    const accounts = status?.accounts || [];
    const activeId = status?.activeAccountId || '';
    const connected = Boolean(status?.connected && activeId);
    const chatgpt = $('providerSelect').value === 'chatgpt';
    const working = state.chatgpt.busy || state.chatgpt.loading;
    $('chatgptAccountControls').hidden = accounts.length === 0;
    $('chatgptSignInButton').hidden = connected;
    const select = $('chatgptAccountSelect');
    const placeholder = node('option', '', 'Choose an account');
    placeholder.value = '';
    placeholder.disabled = true;
    select.replaceChildren(placeholder, ...accounts.map((account) => {
      const label = account.label || account.email || 'ChatGPT account';
      const detail = account.email && !label.toLowerCase().includes(account.email.toLowerCase())
        ? label + ' · ' + account.email : label;
      const option = node('option', '', detail + (account.connected ? '' : ' · reconnect'));
      option.value = account.id;
      return option;
    }));
    select.value = activeId;
    select.disabled = working || state.busy;
    $('chatgptSignInButton').disabled = working || state.busy;
    $('chatgptAddAccount').disabled = working || state.busy;
    $('chatgptReauthorize').disabled = working || state.busy || !activeId;
    $('chatgptSignOut').disabled = working || state.busy || !activeId;
    $('providerSelect').disabled = state.chatgpt.busy;
    $('chatgptStatus').textContent = state.chatgpt.busy ? 'Preparing your account request…'
      : state.chatgpt.loading ? 'Checking your ChatGPT connection…'
        : connected ? 'Signed in with ChatGPT. Load models to see what this account can use.'
          : 'Sign in to choose the models available to your account.';
    $('chatgptPlanNotice').textContent = status?.notice || (connected && !status.planEnabled
      ? 'Plan access is not enabled for this account. Review access with ChatGPT or use Reauthorize.'
      : 'Model access and usage follow the plan and permissions enabled for your ChatGPT account.');
    const catalogReady = connected && state.chatgpt.catalogAccountId === activeId && state.chatgpt.models.length > 0;
    $('modelInput').readOnly = chatgpt && !catalogReady;
    $('refreshModels').disabled = state.modelsLoading || state.chatgpt.busy || (chatgpt && (!connected || state.chatgpt.loading));
    $('refreshModels').textContent = state.modelsLoading ? 'Checking…' : 'Load models';
  }

  function resetChatGPTModel(accountId = '') {
    ++state.modelsEpoch;
    state.modelsLoading = false;
    state.chatgpt.models = [];
    state.chatgpt.catalogAccountId = null;
    state.profiles.chatgpt = {baseUrl: PRESETS.chatgpt.baseUrl, model: '', accountId};
    if (state.config.provider === 'chatgpt') state.config.model = '';
    if ($('providerSelect').value === 'chatgpt') {
      $('modelInput').value = '';
      $('modelList').replaceChildren();
    }
    saveSettings();
    updateConnection();
  }

  function applyChatGPTStatus(data, resetModel = false) {
    const previousId = state.chatgpt.status?.activeAccountId || state.profiles.chatgpt?.accountId || '';
    const activeAccountId = typeof data.activeAccountId === 'string' ? data.activeAccountId : '';
    // Account metadata is held in memory. Access/refresh tokens are never returned to this page.
    state.chatgpt.status = {
      accounts: (Array.isArray(data.accounts) ? data.accounts : []).filter((account) => typeof account.id === 'string').map((account) => ({
        id: account.id,
        label: typeof account.label === 'string' ? account.label : '',
        email: typeof account.email === 'string' ? account.email : '',
        connected: account.connected === true,
        planEnabled: account.planEnabled === true
      })),
      activeAccountId,
      connected: data.connected === true,
      planEnabled: data.planEnabled === true,
      notice: typeof data.notice === 'string' ? data.notice : ''
    };
    if (resetModel || previousId !== activeAccountId) resetChatGPTModel(activeAccountId);
    if (state.config.provider === 'chatgpt') {
      state.connection = state.chatgpt.status.connected
        ? (state.chatgpt.status.planEnabled ? 'ChatGPT account connected' : 'Review ChatGPT access')
        : 'Sign in with ChatGPT';
      updateConnection();
    }
    renderChatGPTStatus();
  }

  async function loadChatGPTStatus() {
    if (state.chatgpt.busy) return;
    const epoch = ++state.chatgpt.epoch;
    state.chatgpt.loading = true;
    renderChatGPTStatus();
    try {
      const data = await requestJSON('/api/chatgpt/status');
      if (epoch !== state.chatgpt.epoch) return;
      applyChatGPTStatus(data);
    } catch (error) {
      if (epoch !== state.chatgpt.epoch) return;
      showConnectionError(error);
    } finally {
      if (epoch === state.chatgpt.epoch) {
        state.chatgpt.loading = false;
        renderChatGPTStatus();
      }
    }
  }

  async function handleChangedChatGPTAccount(error, provider) {
    if (provider !== 'chatgpt' || !['chatgpt_account_changed', 'chatgpt_account_mismatch', 'chatgpt_session_changed'].includes(error.code)) return false;
    // Another tab may have changed the server's active account. Discard its old
    // model association before reading status; never retry on another account.
    resetChatGPTModel(state.chatgpt.status?.activeAccountId || '');
    state.connection = 'Choose a ChatGPT account and model';
    updateConnection();
    await loadChatGPTStatus();
    setConnectionMessage('The ChatGPT account changed. Check the active account, then load and choose its model before trying again.', 'error');
    toast('ChatGPT account changed. Choose the intended account and reload its models.', 'error');
    return true;
  }

  function rememberConnection(config) {
    state.config = config;
    state.hasSavedConnection = true;
    state.profiles[config.provider] = {
      baseUrl: config.baseUrl,
      model: config.model,
      ...(config.provider === 'chatgpt' ? {accountId: state.chatgpt.status?.activeAccountId || ''} : {})
    };
    saveSettings();
    updateConnection();
  }

  async function beginChatGPTSignIn(reconsent = false, addAccount = false) {
    if (state.busy || state.chatgpt.busy || state.chatgpt.loading) return;
    const accountId = addAccount ? undefined : state.chatgpt.status?.activeAccountId;
    if (reconsent && !accountId) { setConnectionMessage('Choose an account before reauthorizing.', 'error'); return; }
    // The explicit sign-in action saves this choice so the OAuth return opens the same provider.
    resetChatGPTModel(accountId || '');
    rememberConnection({provider: 'chatgpt', baseUrl: PRESETS.chatgpt.baseUrl, model: ''});
    state.connection = 'Sign in with ChatGPT';
    updateConnection();
    ++state.chatgpt.epoch;
    state.chatgpt.busy = true;
    renderChatGPTStatus();
    let navigating = false;
    try {
      const payload = accountId ? {accountId, ...(reconsent ? {reconsent: true} : {})} : {};
      const data = await requestJSON('/api/chatgpt/sign-in', jsonOptions('POST', payload));
      const url = new URL(data.authorizationUrl);
      if (url.protocol !== 'https:' || url.hostname !== 'auth.openai.com' || url.port ||
          url.pathname !== '/api/accounts/authorize' || url.username || url.password || url.hash) {
        throw new Error('The sign-in service returned an invalid authorization URL.');
      }
      window.location.assign(url.href);
      navigating = true;
    } catch (error) {
      showConnectionError(error);
    } finally {
      if (!navigating) {
        state.chatgpt.busy = false;
        renderChatGPTStatus();
      }
    }
  }

  async function selectChatGPTAccount() {
    if (state.busy || state.chatgpt.busy || state.chatgpt.loading) { renderChatGPTStatus(); return; }
    const accountId = $('chatgptAccountSelect').value;
    if (!accountId || accountId === state.chatgpt.status?.activeAccountId) return;
    ++state.chatgpt.epoch;
    state.chatgpt.busy = true;
    renderChatGPTStatus();
    try {
      const data = await requestJSON('/api/chatgpt/select', jsonOptions('POST', {accountId}));
      applyChatGPTStatus(data, true);
      setConnectionMessage('Account changed. Load its models before saving this connection.');
    } catch (error) { showConnectionError(error); }
    finally { state.chatgpt.busy = false; renderChatGPTStatus(); }
  }

  async function signOutChatGPTAccount() {
    if (state.busy || state.chatgpt.busy || state.chatgpt.loading) return;
    const accountId = state.chatgpt.status?.activeAccountId;
    if (!accountId) return;
    ++state.chatgpt.epoch;
    state.chatgpt.busy = true;
    renderChatGPTStatus();
    try {
      const data = await requestJSON('/api/chatgpt/sign-out', jsonOptions('POST', {accountId}));
      applyChatGPTStatus(data, true);
      setConnectionMessage(data.notice || 'Signed out of this ChatGPT account on this device.');
    } catch (error) { showConnectionError(error); }
    finally { state.chatgpt.busy = false; renderChatGPTStatus(); }
  }

  function fillModelList(models) {
    $('modelList').replaceChildren(...models.map((model) => {
      const option = node('option');
      option.value = model.id;
      option.label = model.name || model.id;
      return option;
    }));
  }

  async function refreshModels() {
    if (state.busy || state.chatgpt.busy || state.modelsLoading) return;
    const config = connectionFormConfig();
    if (!config.baseUrl) { setConnectionMessage('Enter the provider’s base URL first.'); return; }
    if (config.provider === 'chatgpt' && !state.chatgpt.status?.connected) {
      setConnectionMessage('Continue with ChatGPT before loading models.'); return;
    }
    const epoch = ++state.modelsEpoch;
    state.modelsLoading = true;
    renderChatGPTStatus();
    setConnectionMessage('Connecting to ' + PRESETS[config.provider].name + '…');
    try {
      const data = await requestJSON('/api/models', jsonOptions('POST', providerPayload(config, $('apiKeyInput').value)));
      if (epoch !== state.modelsEpoch) return;
      const models = (Array.isArray(data.models) ? data.models : []).filter((model) => typeof model.id === 'string' && model.id);
      fillModelList(models);
      if (config.provider === 'chatgpt') {
        state.chatgpt.models = models.map(({id, name}) => ({id, name}));
        state.chatgpt.catalogAccountId = state.chatgpt.status?.activeAccountId || null;
        if (!models.some((model) => model.id === $('modelInput').value)) $('modelInput').value = '';
      }
      if (!$('modelInput').value && models.length) $('modelInput').value = models[0].id;
      setConnectionMessage(models.length
        ? models.length + (config.provider === 'chatgpt' ? ' models available to this ChatGPT account. Choose one, then save.' : ' models found. Choose a text-chat model, then save.')
        : config.provider === 'chatgpt'
          ? 'No models were returned for this account. Review your ChatGPT plan and permissions.'
          : 'Connected, but no models were listed. Install an Ollama model or enter a supported model ID.');
    } catch (error) {
      if (epoch === state.modelsEpoch) {
        if (!await handleChangedChatGPTAccount(error, config.provider)) {
          setConnectionMessage(error.message + (config.provider === 'chatgpt' ? '' : ' You can also enter a model ID manually.'), 'error');
        }
      }
    } finally {
      if (epoch === state.modelsEpoch) {
        state.modelsLoading = false;
        renderChatGPTStatus();
      }
    }
  }

  function saveConnection(event) {
    event.preventDefault();
    if (state.busy || state.chatgpt.busy || state.modelsLoading) return;
    const config = connectionFormConfig();
    if (config.provider === 'chatgpt') {
      if (!state.chatgpt.status?.connected || !state.chatgpt.status.planEnabled) {
        setConnectionMessage('Sign in and enable plan access with ChatGPT before saving this connection.', 'error'); return;
      }
      if (state.chatgpt.catalogAccountId !== state.chatgpt.status.activeAccountId ||
          !state.chatgpt.models.some((model) => model.id === config.model)) {
        setConnectionMessage('Load models and choose one available to the active ChatGPT account.', 'error'); return;
      }
    }
    if (!config.baseUrl || !config.model) {
      setConnectionMessage('Enter a base URL and model ID, or use Load models to find one.'); return;
    }
    try {
      const url = new URL(config.baseUrl);
      if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash) throw new Error();
    } catch (_) { setConnectionMessage('Enter a valid http:// or https:// base URL without credentials, query parameters, or a fragment.'); return; }
    const key = $('apiKeyInput').value.trim();
    const slot = keySlot(config.provider, config.baseUrl);
    if (key && !['ollama', 'chatgpt'].includes(config.provider)) state.apiKeys.set(slot, key);
    else state.apiKeys.delete(slot);
    state.connection = config.provider === 'chatgpt' ? 'ChatGPT account connected' : 'Not checked';
    rememberConnection(config);
    $('apiKeyInput').value = '';
    $('connectionDialog').close();
    toast('Connection saved. Send a message when you’re ready.');
    $('promptInput').focus();
  }

  function syncSidebar() {
    $('sidebar').inert = window.matchMedia('(max-width: 760px)').matches && !document.body.classList.contains('sidebar-open');
  }

  function closeSidebar() {
    const restoreFocus = $('sidebar').contains(document.activeElement);
    document.body.classList.remove('sidebar-open'); syncSidebar();
    if (restoreFocus) document.querySelector('[data-action="toggle-sidebar"]')?.focus();
  }

  function toggleSidebar() {
    const opened = document.body.classList.toggle('sidebar-open'); syncSidebar();
    if (opened) $('sidebar').querySelector('button')?.focus();
  }

  function inlineMarkdown(text, parent) {
    const regex = /(\*\*[^*]+\*\*|\x60[^\x60]+\x60|\[[^\]]+\]\(https?:\/\/[^)\s]+\))/g;
    let start = 0;
    for (const match of text.matchAll(regex)) {
      parent.append(document.createTextNode(text.slice(start, match.index)));
      const token = match[0];
      if (token.startsWith('**')) parent.append(node('strong', '', token.slice(2, -2)));
      else if (token.charCodeAt(0) === 96) parent.append(node('code', 'inline-code', token.slice(1, -1)));
      else {
        const link = /^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/.exec(token);
        const anchor = node('a', '', link[1]);
        anchor.href = link[2]; anchor.target = '_blank'; anchor.rel = 'noopener noreferrer';
        parent.append(anchor);
      }
      start = match.index + token.length;
    }
    parent.append(document.createTextNode(text.slice(start)));
  }

  function renderMarkdown(text, target) {
    target.replaceChildren();
    const lines = text.split('\n');
    const fence = String.fromCharCode(96).repeat(3);
    let index = 0, list = null;
    while (index < lines.length) {
      const line = lines[index];
      if (line.trimStart().startsWith(fence)) {
        const lang = line.trim().slice(3).trim().slice(0, 30) || 'code';
        const code = [];
        index++;
        while (index < lines.length && !lines[index].trimStart().startsWith(fence)) code.push(lines[index++]);
        const block = node('div', 'code-block');
        const bar = node('div', 'code-toolbar');
        bar.append(node('span', '', lang));
        const copy = node('button', 'text-button', 'Copy code'); copy.type = 'button';
        copy.addEventListener('click', () => copyText(code.join('\n')));
        bar.append(copy);
        const pre = node('pre'); pre.append(node('code', '', code.join('\n')));
        block.append(bar, pre); target.append(block); list = null;
      } else if (!line.trim()) { list = null; }
      else if (/^\s*[-*]\s+/.test(line) || /^\s*\d+\.\s+/.test(line)) {
        const ordered = /^\s*\d+\./.test(line);
        if (!list || list.tagName !== (ordered ? 'OL' : 'UL')) { list = node(ordered ? 'ol' : 'ul'); target.append(list); }
        const item = node('li'); inlineMarkdown(line.replace(/^\s*(?:[-*]|\d+\.)\s+/, ''), item); list.append(item);
      } else {
        list = null;
        const heading = /^(#{1,4})\s+(.+)$/.exec(line);
        const block = node(heading ? 'h' + Math.min(heading[1].length + 1, 5) : line.startsWith('> ') ? 'blockquote' : 'p');
        inlineMarkdown(heading ? heading[2] : line.replace(/^>\s?/, ''), block);
        target.append(block);
      }
      index++;
    }
  }

  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); toast('Copied to clipboard.'); }
    catch (_) { toast('Clipboard access is unavailable. You can select and copy the text.', 'error'); }
  }

  function renderMessage(message) {
    const article = node('article', 'message ' + message.role);
    const avatar = node('div', 'message-avatar', message.role === 'assistant' ? 'J' : 'You');
    avatar.setAttribute('aria-hidden', 'true');
    const content = node('div', 'message-content');
    const heading = node('div', 'message-heading');
    heading.append(node('strong', '', message.role === 'assistant' ? 'JARVIS' : 'You'));
    if (message.role === 'assistant' && message.model) heading.append(node('span', 'message-model', message.model));
    const body = node('div', 'message-body');
    if (message.role === 'assistant') {
      if (message.content) renderMarkdown(message.content, body);
      else body.append(node('p', 'stream-placeholder', message.status === 'streaming' ? 'Waiting for a response…' : 'No response received.'));
    } else {
      const marker = message.content.indexOf('\n\n[Attached text: ');
      body.textContent = marker >= 0 ? message.content.slice(0, marker) : message.content;
      if (marker >= 0) {
        const fileName = /\[Attached text: ([^\]\n]+)\]/.exec(message.content.slice(marker));
        body.append(node('div', 'message-attachment', 'Text attachment · ' + (fileName?.[1] || 'file')));
      }
    }
    const footer = node('div', 'message-actions');
    if (message.content) {
      const copy = node('button', 'text-button', 'Copy'); copy.type = 'button';
      copy.addEventListener('click', () => copyText(message.content)); footer.append(copy);
      if (message.role === 'assistant' && 'speechSynthesis' in window) {
        const read = node('button', 'text-button', 'Read aloud'); read.type = 'button';
        read.addEventListener('click', () => readAloud(message.content, read)); footer.append(read);
      }
    }
    if (message.status === 'stopped' || message.status === 'error') {
      footer.append(node('span', 'message-status', message.status === 'stopped' ? 'Stopped · not saved' : 'Interrupted · not saved'));
    }
    content.append(heading, body, footer);
    if (message.error) content.append(node('p', 'message-error', message.error));
    article.append(avatar, content);
    return article;
  }

  function renderMessages(scroll = false) {
    const hasMessages = state.messages.length > 0;
    $('welcomeView').hidden = hasMessages;
    $('messages').hidden = !hasMessages;
    document.body.classList.toggle('has-messages', hasMessages);
    $('messages').replaceChildren(...state.messages.map(renderMessage));
    if (scroll) $('chatViewport').scrollTop = $('chatViewport').scrollHeight;
  }

  function renderHistory() {
    const search = $('historySearch').value.trim().toLowerCase();
    const conversations = [...state.conversations]
      .filter((item) => String(item.title).toLowerCase().includes(search))
      .sort((a, b) => Number(b.is_pinned) - Number(a.is_pinned) || String(b.updated_at).localeCompare(String(a.updated_at)));
    $('historyList').replaceChildren();
    if ($('emptyHistory')) $('emptyHistory').hidden = conversations.length > 0;
    if (!conversations.length) {
      $('historyList').append(node('p', 'history-empty', search ? 'No matching conversations.' : 'Your conversations will find a home here.'));
      return;
    }
    for (const chat of conversations) {
      const item = node('div', 'history-item' + (chat.id === state.activeId ? ' active' : ''));
      const open = node('button', 'history-open'); open.type = 'button';
      open.title = chat.title;
      const symbol = node('span', 'history-symbol', chat.is_pinned ? '◇' : '◌'); symbol.setAttribute('aria-hidden', 'true');
      open.append(symbol, node('span', 'history-name', chat.title));
      open.addEventListener('click', () => loadConversation(chat.id));
      const more = node('button', 'history-more', '···'); more.type = 'button';
      more.setAttribute('aria-label', 'Options for ' + chat.title);
      more.setAttribute('aria-haspopup', 'menu');
      more.addEventListener('click', (event) => { event.stopPropagation(); showChatMenu(chat, more); });
      item.append(open, more); $('historyList').append(item);
    }
  }

  async function loadHistory() {
    const data = await requestJSON('/api/conversations');
    state.conversations = data.conversations || [];
    renderHistory();
  }

  async function loadConversation(id) {
    if (state.busy) { toast('Stop the current response before switching chats.'); return; }
    const epoch = ++state.loadEpoch;
    try {
      const data = await requestJSON('/api/conversations/' + id);
      if (epoch !== state.loadEpoch || state.busy) return;
      state.activeId = id; state.temporary = false;
      state.messages = (data.messages || []).map((message) => ({role: message.role, content: message.content, status: 'done'}));
      $('chatTitle').textContent = data.conversation.title;
      clearAttachment(); updateTemporary(); renderMessages(true); renderHistory(); closeSidebar();
    } catch (error) { toast(error.message, 'error'); }
  }

  function newChat() {
    if (state.busy) { toast('Stop the current response before starting a new chat.'); return; }
    ++state.loadEpoch;
    state.messages = []; state.activeId = null;
    $('chatTitle').textContent = state.temporary ? 'Temporary chat' : 'New conversation';
    $('promptInput').value = ''; resizePrompt(); clearAttachment();
    renderMessages(); renderHistory(); closeSidebar(); $('promptInput').focus();
  }

  function updateTemporary() {
    $('temporaryButton').setAttribute('aria-pressed', String(state.temporary));
    $('temporaryButton').classList.toggle('active', state.temporary);
    $('temporaryBadge').hidden = !state.temporary;
    $('composerHint').textContent = state.temporary
      ? 'Temporary chat · not saved in your history. Your provider may retain requests.'
      : 'Enter to send · Shift + Enter for a new line';
  }

  function showChatMenu(chat, anchor) {
    state.menuId = chat.id;
    const menu = $('chatMenu');
    const pin = menu.querySelector('[data-action="pin-chat"]');
    pin.textContent = chat.is_pinned ? 'Unpin conversation' : 'Pin conversation';
    menu.hidden = false;
    const rect = anchor.getBoundingClientRect();
    menu.style.position = 'fixed';
    menu.style.left = Math.min(rect.left, innerWidth - 225) + 'px';
    menu.style.top = Math.min(rect.bottom + 6, innerHeight - 160) + 'px';
    menu.querySelector('button')?.focus();
  }

  function confirmDialog({title, description, value, submit = 'Confirm', danger = false}) {
    return new Promise((resolve) => {
      state.confirmResolve = resolve;
      $('confirmTitle').textContent = title;
      $('confirmDescription').textContent = description;
      $('confirmInput').hidden = value === undefined;
      $('confirmInput').value = value || '';
      $('confirmInput').maxLength = 160;
      $('confirmSubmit').textContent = submit;
      $('confirmSubmit').classList.toggle('danger', danger);
      openDialog('confirmDialog');
      if (value !== undefined) { $('confirmInput').focus(); $('confirmInput').select(); }
    });
  }

  async function chatAction(action) {
    if (state.busy) { toast('Finish or stop the response before changing conversations.'); return; }
    const chat = state.conversations.find((item) => item.id === state.menuId);
    $('chatMenu').hidden = true;
    if (!chat) return;
    try {
      if (action === 'rename-chat') {
        const title = await confirmDialog({title: 'Rename conversation', description: 'Give this conversation a name that is easy to find.', value: chat.title, submit: 'Save name'});
        if (!title) return;
        await requestJSON('/api/conversations/' + chat.id, jsonOptions('PATCH', {title}));
        if (state.activeId === chat.id) $('chatTitle').textContent = title;
      } else if (action === 'pin-chat') {
        await requestJSON('/api/conversations/' + chat.id, jsonOptions('PATCH', {pinned: !chat.is_pinned}));
      } else if (action === 'delete-chat') {
        const approved = await confirmDialog({title: 'Delete conversation?', description: '“' + chat.title + '” and its saved messages will be removed from this device.', submit: 'Delete conversation', danger: true});
        if (!approved) return;
        await requestJSON('/api/conversations/' + chat.id, {method: 'DELETE'});
        if (state.activeId === chat.id) newChat();
      }
      await loadHistory();
    } catch (error) { toast(error.message, 'error'); }
  }

  function setBusy(busy) {
    state.busy = busy;
    $('sendButton').hidden = busy; $('stopButton').hidden = !busy;
    $('promptInput').disabled = busy;
    $('providerButton').disabled = busy;
    $('temporaryButton').disabled = busy;
    document.body.classList.toggle('is-streaming', busy);
  }

  async function sendMessage(event) {
    event.preventDefault();
    if (state.busy || state.chatgpt.busy) return;
    let prompt = $('promptInput').value.trim();
    if (!prompt && !state.attachment) return;
    if (state.config.provider === 'chatgpt' && (!state.chatgpt.status?.connected || !state.chatgpt.status.planEnabled)) {
      openConnections(); toast('Connect your ChatGPT account to start chatting.'); return;
    }
    if (!state.config.model) { openConnections(); toast('Connect a model to start chatting.'); return; }
    if (state.attachment) {
      prompt = (prompt || 'Help me understand this file.') + '\n\n[Attached text: ' + state.attachment.name + ']\n' + state.attachment.text;
    }
    if (prompt.length > 12000) { toast('This message and its attachment exceed 12,000 characters. Please shorten them.', 'error'); return; }
    ++state.loadEpoch;
    const context = state.messages.filter((message) => message.status === 'done').map(({role, content}) => ({role, content})).slice(-28);
    const userMessage = {role: 'user', content: prompt, status: 'pending'};
    const answer = {role: 'assistant', content: '', status: 'streaming', model: state.config.model};
    state.messages.push(userMessage, answer);
    const sendConfig = {
      ...state.config,
      ...(state.config.provider === 'chatgpt' ? {accountId: state.chatgpt.status?.activeAccountId || ''} : {})
    };
    const targetId = state.activeId;
    const temporary = state.temporary;
    $('promptInput').value = ''; resizePrompt(); clearAttachment(); setBusy(true); renderMessages(true);
    state.controller = new AbortController();
    let finished = false, renderPending = false;
    const scheduleRender = () => {
      if (renderPending) return;
      renderPending = true;
      requestAnimationFrame(() => {
        renderPending = false;
        const nearBottom = $('chatViewport').scrollHeight - $('chatViewport').scrollTop - $('chatViewport').clientHeight < 180;
        renderMessages(nearBottom);
      });
    };
    try {
      const response = await fetch('/api/chat', {
        ...jsonOptions('POST', {
          ...providerPayload(sendConfig), messages: [...context, {role: 'user', content: prompt}],
          responseStyle: state.responseStyle, systemPrompt: PERSONAS[state.persona]
        }),
        credentials: 'same-origin', signal: state.controller.signal
      });
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        const error = new Error(payload.error || payload.message || 'The AI connection could not complete this request.');
        if (typeof payload.code === 'string') error.code = payload.code;
        throw error;
      }
      if (!response.body) throw new Error('Streaming is unavailable in this browser.');
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      const consume = (line) => {
        if (!line.trim()) return;
        let data;
        try { data = JSON.parse(line); }
        catch (_) { throw new Error('The provider returned an unreadable response.'); }
        if (data.type === 'token') { answer.content += data.content || ''; scheduleRender(); }
        else if (data.type === 'error') {
          const error = new Error(data.message || 'The response was interrupted.');
          if (typeof data.code === 'string') error.code = data.code;
          throw error;
        }
        else if (data.type === 'done') finished = true;
      };
      try {
        while (true) {
          const {done, value} = await reader.read();
          buffer += done ? decoder.decode() : decoder.decode(value, {stream: true});
          let newline;
          while ((newline = buffer.indexOf('\n')) >= 0) {
            const line = buffer.slice(0, newline); buffer = buffer.slice(newline + 1); consume(line);
          }
          if (done) { if (buffer.trim()) consume(buffer); break; }
        }
      } finally { reader.releaseLock(); }
      if (!finished || !answer.content.trim()) throw new Error('The connection ended before a complete answer arrived. Please try again.');
      answer.status = 'done'; userMessage.status = 'done';
      state.connection = 'Connected'; updateConnection();
      if (!temporary) {
        try {
          let conversationId = targetId;
          if (conversationId === null) {
            const title = prompt.split('\n')[0].slice(0, 70) || 'New conversation';
            const created = await requestJSON('/api/conversations', jsonOptions('POST', {title}));
            conversationId = created.conversationId;
            state.activeId = conversationId;
            $('chatTitle').textContent = title;
          }
          await requestJSON('/api/conversations/' + conversationId + '/messages', jsonOptions('POST', {
            messages: [{role: 'user', content: prompt}, {role: 'assistant', content: answer.content}]
          }));
          try { await loadHistory(); }
          catch (_) { toast('Chat saved, but the history list could not refresh. Reload to see it.', 'error'); }
        } catch (error) {
          answer.error = 'Your response arrived, but this exchange could not be saved. Export this chat to keep it. ' + error.message;
          toast('This response could not be saved. You can export the chat.', 'error');
        }
      }
    } catch (error) {
      answer.status = error.name === 'AbortError' ? 'stopped' : 'error';
      userMessage.status = 'error';
      if (error.name !== 'AbortError') {
        answer.error = error.message;
        state.connection = 'Check connection'; updateConnection();
        await handleChangedChatGPTAccount(error, sendConfig.provider);
      }
    } finally {
      state.controller = null; setBusy(false); renderMessages(true); $('promptInput').focus();
    }
  }

  function resizePrompt() {
    $('promptInput').style.height = 'auto';
    $('promptInput').style.height = Math.min(180, $('promptInput').scrollHeight) + 'px';
  }

  function clearAttachment() {
    state.attachment = null;
    $('attachmentInput').value = '';
    $('attachmentChip').hidden = true;
    $('attachmentChip').replaceChildren();
  }

  async function attachFile(file) {
    if (!file) return;
    if (file.size > 100000 || !/\.(txt|md|csv|json|py|js|html|css)$/i.test(file.name)) {
      toast('Choose a text or code file under 100 KB.', 'error'); return;
    }
    const text = await file.text();
    if (text.includes('\u0000') || text.length > 10000) {
      toast('Use a readable text file with at most 10,000 characters.', 'error'); return;
    }
    state.attachment = {name: file.name.slice(0, 120), text};
    $('attachmentChip').replaceChildren(node('span', '', state.attachment.name));
    const remove = node('button', '', '×'); remove.type = 'button'; remove.setAttribute('aria-label', 'Remove attachment');
    remove.addEventListener('click', clearAttachment); $('attachmentChip').append(remove);
    $('attachmentChip').hidden = false; $('promptInput').focus();
  }

  function exportChat() {
    if (!state.messages.length) { toast('Start a conversation before exporting.'); return; }
    const title = $('chatTitle').textContent;
    const text = '# ' + title + '\n\nExported from JARVIS · ' + new Date().toISOString() + '\n\n' +
      state.messages.map((message) => '## ' + (message.role === 'user' ? 'You' : 'JARVIS') + '\n\n' + message.content +
        (['error', 'stopped'].includes(message.status) ? '\n\n[Incomplete response]' : '')).join('\n\n---\n\n');
    const url = URL.createObjectURL(new Blob([text], {type: 'text/markdown;charset=utf-8'}));
    const anchor = node('a'); anchor.href = url;
    anchor.download = title.replace(/[^a-z0-9]+/gi, '-').slice(0, 70).replace(/^-|-$/g, '') + '.md';
    document.body.append(anchor); anchor.click(); anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function wallpaperDB() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open('jarvis-wallpapers', 1);
      request.onupgradeneeded = () => request.result.createObjectStore('images');
      request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error);
    });
  }

  async function storedWallpaper(value) {
    const db = await wallpaperDB();
    return new Promise((resolve, reject) => {
      const transaction = db.transaction('images', value === undefined ? 'readonly' : 'readwrite');
      const store = transaction.objectStore('images');
      const request = value === undefined ? store.get('custom') : value === null ? store.delete('custom') : store.put(value, 'custom');
      let result;
      request.onsuccess = () => { result = request.result; };
      transaction.oncomplete = () => { db.close(); resolve(result); };
      transaction.onerror = () => { db.close(); reject(transaction.error); };
    });
  }

  function applyAppearance() {
    const {wallpaper, dim, blur, accent} = state.appearance;
    document.body.dataset.wallpaper = wallpaper;
    document.body.dataset.accent = accent;
    document.documentElement.style.setProperty('--wallpaper-dim', String(dim / 100));
    document.documentElement.style.setProperty('--wallpaper-blur', blur + 'px');
    $('wallpaperDim').value = dim; $('wallpaperBlur').value = blur;
    $('dimValue').textContent = dim + '%'; $('blurValue').textContent = blur + 'px';
    all('[data-wallpaper]').filter((element) => element !== document.body).forEach((button) => {
      button.classList.toggle('selected', button.dataset.wallpaper === wallpaper);
      button.setAttribute('aria-pressed', String(button.dataset.wallpaper === wallpaper));
    });
    all('[data-accent]').filter((element) => element !== document.body).forEach((button) => {
      button.classList.toggle('selected', button.dataset.accent === accent);
      button.setAttribute('aria-pressed', String(button.dataset.accent === accent));
    });
  }

  async function uploadWallpaper(file) {
    if (!file) return;
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 8 * 1024 * 1024) {
      toast('Choose a JPG, PNG, or WebP wallpaper under 8 MB.', 'error'); return;
    }
    try {
      const bitmap = await createImageBitmap(file);
      const scale = Math.min(1, 2560 / bitmap.width, 1600 / bitmap.height);
      const canvas = node('canvas'); canvas.width = Math.round(bitmap.width * scale); canvas.height = Math.round(bitmap.height * scale);
      canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height); bitmap.close();
      const image = canvas.toDataURL('image/jpeg', 0.86);
      await storedWallpaper(image);
      document.documentElement.style.setProperty('--wallpaper-image', 'url("' + image + '")');
      state.appearance.wallpaper = 'custom'; applyAppearance(); saveSettings();
      toast('Your wallpaper is ready. It stays in this browser.');
    } catch (_) { toast('That image could not be saved. Try a smaller image or allow browser storage.', 'error'); }
    $('wallpaperInput').value = '';
  }

  async function initAppearance() {
    applyAppearance();
    if (state.appearance.wallpaper === 'custom') {
      try {
        const image = await storedWallpaper();
        if (typeof image === 'string' && image.startsWith('data:image/jpeg;base64,')) {
          document.documentElement.style.setProperty('--wallpaper-image', 'url("' + image + '")');
        } else { state.appearance.wallpaper = 'aurora'; applyAppearance(); saveSettings(); }
      } catch (_) { state.appearance.wallpaper = 'aurora'; applyAppearance(); }
    }
  }

  function startVoice() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) { toast('Voice input is unavailable in this browser. You can still type your message.'); return; }
    if (state.busy) return;
    if (state.listening) { state.recognition?.stop(); return; }
    const recognition = new SpeechRecognition();
    state.recognition = recognition; recognition.lang = navigator.language || 'en-US';
    recognition.interimResults = false; recognition.continuous = false;
    recognition.onstart = () => {
      state.listening = true; $('micButton')?.classList.add('listening');
      $('micButton')?.setAttribute('aria-pressed', 'true'); toast('Listening. Speak your message.');
    };
    recognition.onresult = (event) => {
      const text = [...event.results].map((result) => result[0].transcript).join(' ');
      $('promptInput').value += ($('promptInput').value ? ' ' : '') + text;
      resizePrompt(); $('promptInput').focus();
    };
    recognition.onerror = (event) => toast(event.error === 'not-allowed' ? 'Allow microphone access in your browser to use voice input.' : 'Voice input could not finish. Please try again or type your message.', 'error');
    recognition.onend = () => {
      state.listening = false; $('micButton')?.classList.remove('listening');
      $('micButton')?.setAttribute('aria-pressed', 'false');
    };
    try { recognition.start(); }
    catch (_) { toast('The microphone is unavailable right now.', 'error'); }
  }

  function readAloud(text, button) {
    if (speechSynthesis.speaking) { speechSynthesis.cancel(); return; }
    const utterance = new SpeechSynthesisUtterance(text.replace(/[*#\x60]/g, '').slice(0, 20000));
    state.utterance = utterance;
    utterance.onstart = () => { button.textContent = 'Stop reading'; };
    utterance.onend = utterance.onerror = () => { button.textContent = 'Read aloud'; state.utterance = null; };
    speechSynthesis.speak(utterance);
  }

  function updateClock() {
    const now = new Date();
    if ($('localClock')) $('localClock').textContent = now.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
    if ($('localDate')) $('localDate').textContent = now.toLocaleDateString([], {weekday: 'short', month: 'short', day: 'numeric'});
  }

  function wireEvents() {
    $('composerForm').addEventListener('submit', sendMessage);
    $('promptInput').addEventListener('input', resizePrompt);
    $('promptInput').addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); $('composerForm').requestSubmit(); }
    });
    $('stopButton').addEventListener('click', () => state.controller?.abort());
    $('connectionForm').addEventListener('submit', saveConnection);
    $('refreshModels').addEventListener('click', refreshModels);
    $('chatgptSignInButton').addEventListener('click', () => beginChatGPTSignIn());
    $('chatgptAddAccount').addEventListener('click', () => beginChatGPTSignIn(false, true));
    $('chatgptReauthorize').addEventListener('click', () => beginChatGPTSignIn(true));
    $('chatgptSignOut').addEventListener('click', signOutChatGPTAccount);
    $('chatgptAccountSelect').addEventListener('change', selectChatGPTAccount);
    $('providerSelect').addEventListener('change', () => {
      ++state.modelsEpoch;
      state.modelsLoading = false;
      const provider = $('providerSelect').value;
      const profile = state.profiles[provider] || state.providers.find((item) => item.id === provider) || PRESETS[provider];
      $('baseUrlInput').value = provider === 'chatgpt' ? PRESETS.chatgpt.baseUrl : profile.baseUrl || PRESETS[provider].baseUrl || '';
      $('modelInput').value = provider === 'chatgpt' ? profile.model || ''
        : profile.model || state.providers.find((item) => item.id === provider)?.model || PRESETS[provider].model || '';
      $('apiKeyInput').value = provider === 'chatgpt' ? '' : state.apiKeys.get(keySlot(provider, $('baseUrlInput').value)) || '';
      $('modelList').replaceChildren(); setConnectionMessage(''); updateKeyHelp();
      if (provider === 'chatgpt') { fillModelList(state.chatgpt.models); loadChatGPTStatus(); }
    });
    $('baseUrlInput').addEventListener('change', () => {
      ++state.modelsEpoch; $('modelList').replaceChildren();
      $('apiKeyInput').value = state.apiKeys.get(keySlot($('providerSelect').value, $('baseUrlInput').value)) || '';
    });
    $('historySearch').addEventListener('input', renderHistory);
    $('responseStyleSelect').value = state.responseStyle;
    $('responseStyleSelect').addEventListener('change', () => { state.responseStyle = $('responseStyleSelect').value; saveSettings(); });
    $('personaSelect').value = state.persona;
    $('personaSelect').addEventListener('change', () => { state.persona = $('personaSelect').value; saveSettings(); });
    $('attachmentInput').addEventListener('change', () => attachFile($('attachmentInput').files[0]).catch(() => toast('This file could not be read.', 'error')));
    $('wallpaperInput').addEventListener('change', () => uploadWallpaper($('wallpaperInput').files[0]));
    $('wallpaperDim').addEventListener('input', () => { state.appearance.dim = Number($('wallpaperDim').value); applyAppearance(); saveSettings(); });
    $('wallpaperBlur').addEventListener('input', () => { state.appearance.blur = Number($('wallpaperBlur').value); applyAppearance(); saveSettings(); });
    $('sidebarBackdrop').addEventListener('click', closeSidebar);
    $('confirmForm').addEventListener('submit', (event) => {
      event.preventDefault();
      const result = $('confirmInput').hidden ? true : $('confirmInput').value.trim();
      if (!result) return;
      const resolve = state.confirmResolve; state.confirmResolve = null; $('confirmDialog').close(); resolve?.(result);
    });
    $('confirmDialog').addEventListener('close', () => {
      const resolve = state.confirmResolve; state.confirmResolve = null; resolve?.(null);
    });
    document.addEventListener('click', (event) => {
      const close = event.target.closest('[data-close]');
      if (close) { close.closest('dialog')?.close(); return; }
      const prompt = event.target.closest('[data-prompt]');
      if (prompt) {
        if (state.busy) { toast('Stop the current response before choosing a new prompt.'); return; }
        $('promptInput').value = prompt.dataset.prompt;
        if (prompt.dataset.persona && PERSONAS[prompt.dataset.persona] !== undefined) {
          state.persona = prompt.dataset.persona; $('personaSelect').value = state.persona; saveSettings();
        }
        prompt.closest('dialog')?.close(); resizePrompt(); $('promptInput').focus(); return;
      }
      const wallpaper = event.target.closest('button[data-wallpaper]');
      if (wallpaper) {
        state.appearance.wallpaper = wallpaper.dataset.wallpaper;
        document.documentElement.style.removeProperty('--wallpaper-image');
        applyAppearance(); saveSettings(); return;
      }
      const accent = event.target.closest('button[data-accent]');
      if (accent) { state.appearance.accent = accent.dataset.accent; applyAppearance(); saveSettings(); return; }
      const action = event.target.closest('[data-action]')?.dataset.action;
      const actions = {
        'new-chat': newChat,
        'toggle-sidebar': toggleSidebar,
        'open-connections': openConnections,
        'open-appearance': () => openDialog('appearanceDialog'),
        'open-library': () => openDialog('libraryDialog'),
        'attach-file': () => $('attachmentInput').click(),
        'upload-wallpaper': () => $('wallpaperInput').click(),
        'export-chat': exportChat,
        'voice-input': startVoice,
        'toggle-temporary': () => { if (!state.busy) { state.temporary = !state.temporary; newChat(); updateTemporary(); } },
        'reset-appearance': () => {
          state.appearance = {wallpaper: 'aurora', dim: 45, blur: 0, accent: 'cyan'};
          document.documentElement.style.removeProperty('--wallpaper-image');
          storedWallpaper(null).catch(() => {}); applyAppearance(); saveSettings(); toast('Appearance reset.');
        }
      };
      if (['rename-chat', 'pin-chat', 'delete-chat'].includes(action)) chatAction(action);
      else actions[action]?.();
      if (!event.target.closest('#chatMenu') && !event.target.closest('.history-more')) $('chatMenu').hidden = true;
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') { $('chatMenu').hidden = true; closeSidebar(); }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); openConnections(); }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'n') { event.preventDefault(); newChat(); }
    });
    window.addEventListener('pagehide', () => {
      state.controller?.abort(); state.recognition?.stop(); window.speechSynthesis?.cancel(); state.apiKeys.clear();
    });
    window.addEventListener('resize', syncSidebar);
    syncSidebar();
    const supportsVoice = Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
    if ($('micButton') && !supportsVoice) {
      $('micButton').disabled = true; $('micButton').title = 'Voice input is not available in this browser';
    }
  }

  async function init() {
    readSettings(); wireEvents(); updateClock(); setInterval(updateClock, 30000);
    await initAppearance(); updateConnection(); updateTemporary(); renderMessages(); renderHistory();
    try {
      const config = await requestJSON('/api/config');
      state.serverConfig = config; state.providers = config.providers || [];
      if (!state.hasSavedConnection && PRESETS[config.provider]) {
        state.config = {
          provider: config.provider,
          baseUrl: config.provider === 'chatgpt' ? PRESETS.chatgpt.baseUrl : config.baseUrl || PRESETS[config.provider].baseUrl,
          model: config.provider === 'chatgpt' ? '' : config.model || PRESETS[config.provider].model || ''
        };
      }
      updateConnection(); await loadHistory();
    } catch (error) { toast(error.message, 'error'); }
    if (new URLSearchParams(location.search).has('settings')) openConnections();
    else if (state.config.provider === 'chatgpt') loadChatGPTStatus();
  }
  init().catch(() => toast('JARVIS could not finish starting. Refresh the page to try again.', 'error'));
})();
