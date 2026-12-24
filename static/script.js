
// ================================================
// 1. GET HTML ELEMENTS
// ================================================

const appShell = document.getElementById("app-shell");
const conversationList = document.getElementById("conversation-list");
const newChatButton = document.getElementById("new-chat-button");
const chatForm = document.getElementById("chat-form");
const messageInput = document.getElementById("message-input");
const sendButton = document.getElementById("send-button");
const chatMessages = document.getElementById("chat-messages");
const themeToggle = document.getElementById("theme-toggle");

let activeConversationId = Number(
    appShell.dataset.activeConversationId
);

const currentUserEmail =
    appShell.dataset.currentUserEmail || "Team member";

const currentUserName =
    appShell.dataset.currentUserName || currentUserEmail;


// ================================================
// 2. DARK MODE AND LIGHT MODE
// ================================================

function applyTheme(theme) {
    if (theme === "light") {
        appShell.dataset.theme = "light";
    } else {
        delete appShell.dataset.theme;
    }

    if (themeToggle) {
        const icon = themeToggle.querySelector(".theme-icon");

        if (icon) {
            icon.textContent = theme === "light" ? "☀" : "☾";
        }

        themeToggle.setAttribute(
            "aria-label",
            theme === "light"
                ? "Switch to dark mode"
                : "Switch to light mode"
        );

        themeToggle.title =
            theme === "light"
                ? "Switch to dark mode"
                : "Switch to light mode";
    }
}

// Restore the previously selected theme.
let savedTheme = "dark";

try {
    savedTheme = localStorage.getItem("team-workspace-theme") || "dark";
} catch (error) {
    savedTheme = "dark";
}

applyTheme(savedTheme);

// Change theme when the user clicks the button.
if (themeToggle) {
    themeToggle.addEventListener("click", () => {
        const currentTheme =
            appShell.dataset.theme === "light" ? "light" : "dark";

        const newTheme =
            currentTheme === "dark" ? "light" : "dark";

        applyTheme(newTheme);

        try {
            localStorage.setItem("team-workspace-theme", newTheme);
        } catch (error) {
            // The theme still works for the current page.
        }
    });
}


// ================================================
// 3. SCROLL AND INPUT HELPERS
// ================================================

function scrollToBottom() {
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

function autoResizeInput() {
    messageInput.style.height = "auto";

    messageInput.style.height =
        `${Math.min(messageInput.scrollHeight, 140)}px`;
}


// ================================================
// 4. COPY TEXT TO CLIPBOARD
// ================================================

async function copyTextToClipboard(text) {
    if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return;
    }

    const tempTextarea = document.createElement("textarea");

    tempTextarea.value = text;
    tempTextarea.style.position = "fixed";
    tempTextarea.style.opacity = "0";

    document.body.appendChild(tempTextarea);

    tempTextarea.select();
    document.execCommand("copy");

    document.body.removeChild(tempTextarea);
}


// ================================================
// 5. CODE BLOCK COPY BUTTONS
// ================================================

function addCopyButtons(container) {
    const preBlocks = container.querySelectorAll("pre");

    preBlocks.forEach((pre) => {
        if (
            pre.parentElement &&
            pre.parentElement.classList.contains("code-block-wrapper")
        ) {
            return;
        }

        const wrapper = document.createElement("div");
        wrapper.className = "code-block-wrapper";

        const copyButton = document.createElement("button");

        copyButton.type = "button";
        copyButton.className = "copy-code-button";
        copyButton.textContent = "Copy";

        copyButton.addEventListener("click", async () => {
            const codeElement = pre.querySelector("code");

            const codeText = codeElement
                ? codeElement.textContent
                : pre.textContent;

            try {
                await copyTextToClipboard(codeText);

                copyButton.textContent = "Copied!";

            } catch (error) {
                copyButton.textContent = "Failed";
            }

            setTimeout(() => {
                copyButton.textContent = "Copy";
            }, 1500);
        });

        pre.parentNode.insertBefore(wrapper, pre);

        wrapper.appendChild(copyButton);
        wrapper.appendChild(pre);
    });
}


// ================================================
// 6. SAFE MARKDOWN RENDERING
// ================================================

function renderAiMessage(element, markdownText) {
    if (
        typeof marked !== "undefined" &&
        typeof DOMPurify !== "undefined"
    ) {
        const rawHtml = marked.parse(markdownText, {
            breaks: true
        });

        const cleanHtml = DOMPurify.sanitize(rawHtml);

        element.innerHTML = cleanHtml;

        addCopyButtons(element);

    } else {
        element.textContent = markdownText;
    }
}


// ================================================
// 7. CREATE MESSAGE ELEMENTS
// ================================================

function createMessageElement(text, className, sender) {
    const messageDiv = document.createElement("div");

    messageDiv.className = `message ${className}`;

    const messageHeader = document.createElement("div");
    messageHeader.className = "message-header";

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";

    const senderLabel = document.createElement("strong");
    senderLabel.className = "message-sender";

    if (className === "user-message") {
        avatar.textContent = sender.charAt(0).toUpperCase();
        senderLabel.textContent = sender;
    } else {
        avatar.textContent = "✦";
        senderLabel.textContent = "AI Assistant";
    }

    const contentDiv = document.createElement("div");
    contentDiv.className = "message-content";

    messageHeader.appendChild(avatar);
    messageHeader.appendChild(senderLabel);

    messageDiv.appendChild(messageHeader);
    messageDiv.appendChild(contentDiv);

    if (className === "ai-message") {
        renderAiMessage(contentDiv, text);
    } else {
        contentDiv.textContent = text;
    }

    return messageDiv;
}


// ================================================
// 8. ADD A MESSAGE TO THE CHAT
// ================================================

function addPlainMessage(text, className, sender = null) {
    const messageDiv = createMessageElement(
        text,
        className,
        sender || "Team member"
    );

    chatMessages.appendChild(messageDiv);

    scrollToBottom();

    return messageDiv;
}


// ================================================
// 9. WELCOME SCREEN
// ================================================

function showWelcomeScreen() {
    const welcome = document.createElement("div");

    welcome.className = "welcome-screen";

    const icon = document.createElement("div");
    icon.className = "welcome-icon";
    icon.textContent = "✦";

    const heading = document.createElement("h2");
    heading.textContent = "Welcome to your Team Workspace";

    const description = document.createElement("p");

    description.textContent =
        "Collaborate with your team and use AI to explore ideas, solve problems, and get work done.";

    const note = document.createElement("div");

    note.className = "welcome-note";
    note.textContent =
        "Messages are shared with members of your team.";

    welcome.appendChild(icon);
    welcome.appendChild(heading);
    welcome.appendChild(description);
    welcome.appendChild(note);

    chatMessages.appendChild(welcome);
}


// ================================================
// 10. UPDATE ACTIVE CONVERSATION
// ================================================

function setActiveSidebarItem(conversationId) {
    activeConversationId = Number(conversationId);

    appShell.dataset.activeConversationId =
        String(activeConversationId);

    conversationList
        .querySelectorAll(".conversation-item")
        .forEach((item) => {

            const isMatch =
                Number(item.dataset.conversationId) ===
                activeConversationId;

            item.classList.toggle("active", isMatch);
        });

    window.history.replaceState(
        null,
        "",
        `/?conversation_id=${activeConversationId}`
    );
}


// ================================================
// 11. LOAD CONVERSATION MESSAGES
// ================================================

function renderMessagesList(messages) {
    chatMessages.innerHTML = "";

    if (!messages || messages.length === 0) {
        showWelcomeScreen();
        return;
    }

    messages.forEach((msg) => {
        if (msg.role === "user") {

            addPlainMessage(
                msg.content,
                "user-message",
                msg.sender || "Team member"
            );

        } else {

            const aiMessage = createMessageElement(
                msg.content,
                "ai-message",
                "AI Assistant"
            );

            chatMessages.appendChild(aiMessage);
        }
    });

    scrollToBottom();
}


// ================================================
// 12. CREATE SIDEBAR CONVERSATION ITEM
// ================================================

function createConversationListItem(id, title) {
    const li = document.createElement("li");

    li.className = "conversation-item";
    li.dataset.conversationId = String(id);

    const selectButton = document.createElement("button");

    selectButton.type = "button";
    selectButton.className = "conversation-select";
    selectButton.title = title;

    const icon = document.createElement("span");

    icon.className = "conversation-icon";
    icon.textContent = "▤";

    const titleSpan = document.createElement("span");

    titleSpan.className = "conversation-title";
    titleSpan.textContent = title;

    selectButton.appendChild(icon);
    selectButton.appendChild(titleSpan);

    const deleteButton = document.createElement("button");

    deleteButton.type = "button";
    deleteButton.className = "conversation-delete";
    deleteButton.title = "Delete conversation";
    deleteButton.setAttribute(
        "aria-label",
        "Delete conversation"
    );

    deleteButton.textContent = "\u00d7";

    li.appendChild(selectButton);
    li.appendChild(deleteButton);

    return li;
}


// ================================================
// 13. RENDER SAVED AI MESSAGES ON PAGE LOAD
// ================================================

document
    .querySelectorAll("#chat-messages .ai-message")
    .forEach((element) => {

        const contentDiv =
            element.querySelector(".message-content") ||
            element.querySelector(":scope > div");

        if (contentDiv) {
            renderAiMessage(
                contentDiv,
                contentDiv.textContent
            );
        }
    });

scrollToBottom();


// ================================================
// 14. CONVERSATION SWITCHING AND DELETION
// ================================================

conversationList.addEventListener("click", async (event) => {

    const deleteButton =
        event.target.closest(".conversation-delete");

    const selectButton =
        event.target.closest(".conversation-select");

    const item =
        event.target.closest(".conversation-item");

    if (!item) {
        return;
    }

    const conversationId =
        Number(item.dataset.conversationId);


    // DELETE CONVERSATION

    if (deleteButton) {

        const confirmed = window.confirm(
            "Delete this conversation? This cannot be undone."
        );

        if (!confirmed) {
            return;
        }

        try {
            const response = await fetch(
                `/conversations/${conversationId}`,
                {
                    method: "DELETE"
                }
            );

            if (response.redirected) {
                window.location.href = response.url;
                return;
            }

            if (!response.ok) {
                alert(
                    "Could not delete conversation. Please try again."
                );
                return;
            }

            if (conversationId === activeConversationId) {

                window.location.href = "/";

            } else {

                item.remove();

            }

        } catch (error) {

            alert(
                "Could not reach the server. Please try again."
            );

        }

        return;
    }


    // SWITCH CONVERSATION

    if (
        selectButton &&
        conversationId !== activeConversationId
    ) {

        try {
            const response = await fetch(
                `/conversations/${conversationId}`
            );

            if (response.redirected) {
                window.location.href = response.url;
                return;
            }

            if (!response.ok) {
                alert(
                    "Could not load conversation. Please try again."
                );
                return;
            }

            const data = await response.json();

            setActiveSidebarItem(data.id);

            renderMessagesList(data.messages);

            messageInput.focus();

        } catch (error) {

            alert(
                "Could not reach the server. Please try again."
            );

        }
    }
});


// ================================================
// 15. CREATE NEW CONVERSATION
// ================================================

newChatButton.addEventListener("click", async () => {

    newChatButton.disabled = true;

    try {
        const response = await fetch(
            "/conversations",
            {
                method: "POST"
            }
        );

        if (response.redirected) {
            window.location.href = response.url;
            return;
        }

        if (!response.ok) {
            alert(
                "Could not create a new conversation. Please try again."
            );
            return;
        }

        const data = await response.json();

        const newItem = createConversationListItem(
            data.id,
            data.title
        );

        conversationList.prepend(newItem);

        setActiveSidebarItem(data.id);

        renderMessagesList([]);

        messageInput.focus();

    } catch (error) {

        alert(
            "Could not reach the server. Please try again."
        );

    } finally {

        newChatButton.disabled = false;

    }
});


// ================================================
// 16. AUTO-RESIZE TEXTAREA
// ================================================

messageInput.addEventListener(
    "input",
    autoResizeInput
);


// ================================================
// 17. ENTER TO SEND MESSAGE
// ================================================

messageInput.addEventListener("keydown", (event) => {

    if (
        event.key === "Enter" &&
        !event.shiftKey &&
        !event.isComposing
    ) {

        event.preventDefault();

        chatForm.requestSubmit();
    }
});


// ================================================
// 18. SEND MESSAGE AND RECEIVE AI RESPONSE
// ================================================

chatForm.addEventListener("submit", async (event) => {

    event.preventDefault();

    const userText = messageInput.value.trim();

    if (!userText) {
        return;
    }

    const sendByVoice = lastInputWasVoice;
    lastInputWasVoice = false;
    stopSpeaking();

    const isFirstUserMessage =
        chatMessages.querySelectorAll(".user-message").length === 0;


    // DISPLAY USER MESSAGE USING USERNAME

    addPlainMessage(
        userText,
        "user-message",
        currentUserName
    );

    messageInput.value = "";

    autoResizeInput();


    // DISABLE INPUT WHILE AI IS RESPONDING

    messageInput.disabled = true;
    sendButton.disabled = true;


    // CREATE AI RESPONSE BUBBLE

    const aiMessageDiv = createMessageElement(
        "",
        "ai-message",
        "AI Assistant"
    );

    aiMessageDiv.classList.add("thinking");

    const aiBubble =
        aiMessageDiv.querySelector(".message-content");

    aiBubble.textContent = "Thinking...";

    chatMessages.appendChild(aiMessageDiv);

    scrollToBottom();

    let spoke = false;

    try {

        // SEND REQUEST TO FLASK BACKEND

        const response = await fetch(
            "/chat",
            {
                method: "POST",

                headers: {
                    "Content-Type": "application/json"
                },

                body: JSON.stringify({
                    message: userText,
                    conversation_id: activeConversationId
                })
            }
        );


        // HANDLE LOGIN REDIRECT

        if (response.redirected) {
            window.location.href = response.url;
            return;
        }


        // HANDLE SERVER ERRORS

        if (!response.ok) {

            const errorText = await response.text();

            aiMessageDiv.classList.remove("thinking");

            aiBubble.textContent =
                errorText ||
                "Sorry, something went wrong. Please try again.";

            return;
        }


        if (!response.body) {

            aiMessageDiv.classList.remove("thinking");

            aiBubble.textContent =
                "Sorry, I didn't receive a valid response.";

            return;
        }


        // READ STREAMED AI RESPONSE

        const reader = response.body.getReader();

        const decoder = new TextDecoder();

        let accumulatedText = "";

        while (true) {

            const { value, done } = await reader.read();

            if (done) {
                break;
            }

            const chunkText = decoder.decode(
                value,
                { stream: true }
            );

            if (chunkText) {

                if (accumulatedText === "") {

                    aiMessageDiv.classList.remove("thinking");

                    aiBubble.textContent = "";
                }

                accumulatedText += chunkText;

                renderAiMessage(
                    aiBubble,
                    accumulatedText
                );

                scrollToBottom();
            }
        }


        // FLUSH REMAINING STREAM DATA

        const remainingText = decoder.decode();

        if (remainingText) {

            aiMessageDiv.classList.remove("thinking");

            accumulatedText += remainingText;

            renderAiMessage(
                aiBubble,
                accumulatedText
            );

            scrollToBottom();
        }


        // HANDLE EMPTY RESPONSE

        if (!accumulatedText) {

            aiMessageDiv.classList.remove("thinking");

            aiBubble.textContent =
                "Sorry, I didn't receive a valid response.";

            return;
        }

        if (sendByVoice || voiceMode) {
            spoke = true;
            speakText(accumulatedText, startListening);
        }


        // UPDATE SIDEBAR TITLE

        const activeItem = conversationList.querySelector(
            `.conversation-item[data-conversation-id="${activeConversationId}"]`
        );

        if (activeItem) {

            if (isFirstUserMessage) {

                const selectButton =
                    activeItem.querySelector(".conversation-select");

                const titleSpan =
                    activeItem.querySelector(".conversation-title");

                const newTitle = userText.slice(0, 40);

                if (titleSpan) {
                    titleSpan.textContent = newTitle;
                } else if (selectButton) {
                    selectButton.textContent = newTitle;
                }

                if (selectButton) {
                    selectButton.title = newTitle;
                }
            }

            conversationList.prepend(activeItem);
        }

    } catch (error) {

        // HANDLE NETWORK OR STREAMING ERRORS

        aiMessageDiv.classList.remove("thinking");

        aiBubble.textContent =
            "Sorry, could not reach the server. Please try again.";

    } finally {

        // RE-ENABLE INPUT

        messageInput.disabled = false;

        sendButton.disabled = false;

        messageInput.focus();

        scrollToBottom();

        // If voice mode is on and nothing was spoken (an error), listen again.
        if (voiceMode && !spoke) {
            startListening();
        }
    }
});


// ================================================
// 18B. GEMINI LIVE VOICE ASSISTANT
// ================================================

let lastInputWasVoice = false;
let voiceMode = false;

const micButton = document.getElementById("mic-button");

// Full-screen voice interface
const voiceScreen = document.getElementById("voice-screen");
const voiceOrb = document.getElementById("voice-orb");
const voiceStatus = document.getElementById("voice-status");

const voiceMuteButton = document.getElementById("voice-mute-button");
const voiceCloseButton = document.getElementById("voice-close-button");
const voiceMenuButton = document.getElementById("voice-menu-button");
const voiceSettingsButton = document.getElementById("voice-settings-button");

let voiceMuted = false;

function setVoiceScreenState(state, message) {
    voiceScreen.classList.remove("listening", "speaking");
    voiceScreen.classList.add(state);
    voiceStatus.textContent = message;
}

function openVoiceScreen() {
    voiceScreen.classList.add("active");
    voiceScreen.setAttribute("aria-hidden", "false");
    setVoiceScreenState("listening", "Connecting...");
}

function closeVoiceScreen() {
    voiceScreen.classList.remove("active", "listening", "speaking");
    voiceScreen.setAttribute("aria-hidden", "true");
}

let voiceSocket = null;
let microphoneStream = null;
let audioContext = null;
let processor = null;
let audioSource = null;

let isVoiceConnected = false;
let isMicrophoneActive = false;

let nextAudioTime = 0;
let activeAudioSources = [];

const defaultPlaceholder = messageInput.placeholder;

// ================================================
// VOICE STATUS
// ================================================

function setVoiceStatus(message) {
    messageInput.placeholder = message;

    if (voiceStatus) {
        voiceStatus.textContent = message;
    }
}

// ================================================
// STOP PLAYING AUDIO
// ================================================

function stopSpeaking() {
    activeAudioSources.forEach((source) => {
        try {
            source.stop();
        } catch (error) {
            // Audio may already have stopped.
        }
    });

    activeAudioSources = [];
    nextAudioTime = 0;
}

// ================================================
// CONVERT BASE64 TO AUDIO DATA
// ================================================

function base64ToBytes(base64) {
    const binary = atob(base64);
    const bytes = new Uint8Array(binary.length);

    for (let i = 0; i < binary.length; i++) {
        bytes[i] = binary.charCodeAt(i);
    }

    return bytes;
}

// ================================================
// CONVERT AUDIO DATA TO BASE64
// ================================================

function bytesToBase64(bytes) {
    let binary = "";

    for (let i = 0; i < bytes.length; i++) {
        binary += String.fromCharCode(bytes[i]);
    }

    return btoa(binary);
}

// ================================================
// CONVERT FLOAT AUDIO TO PCM16
// ================================================

function convertToPCM16(floatData) {
    const pcmData = new Int16Array(floatData.length);

    for (let i = 0; i < floatData.length; i++) {
        const sample = Math.max(-1, Math.min(1, floatData[i]));

        pcmData[i] =
            sample < 0
                ? sample * 32768
                : sample * 32767;
    }

    return pcmData;
}


// ================================================
// CONNECT TO GEMINI LIVE
// ================================================

async function connectGeminiLive() {
    try {
        setVoiceStatus("Connecting to Gemini Live...");

        const response = await fetch("/voice/token", {
            method: "POST"
        });

        if (!response.ok) {
            throw new Error("Could not create Gemini voice token.");
        }

        const tokenData = await response.json();

        const socketUrl =
            "wss://generativelanguage.googleapis.com/ws/" +
            "google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContentConstrained" +
            "?access_token=" +
            tokenData.token;
        voiceSocket = new WebSocket(socketUrl);

        voiceSocket.onopen = () => {
            // The backend has already configured the Live session.
            // Send the initial setup message required by the WebSocket.
            voiceSocket.send(JSON.stringify({
                setup: {
                    model: `models/${tokenData.model}`
                }
            }));
        };



        voiceSocket.onmessage = async (event) => {
            try {
                let message = event.data;

                // Convert Blob messages into text.
                if (message instanceof Blob) {
                    message = await message.text();
                }

                const data = JSON.parse(message);

                if (data.setupComplete) {
                    isVoiceConnected = true;
                    setVoiceStatus("Connected. Start speaking...");
                    startMicrophone();
                }

                if (data.error) {
                    console.error("Gemini Live error:", data.error);
                    setVoiceStatus("Gemini connection error.");
                    stopVoiceMode();
                    return;
                }

                handleGeminiMessage(data);

            } catch (error) {
                console.error("Gemini message parsing error:", error);
            }
        };


        voiceSocket.onerror = (error) => {
            console.error("Gemini WebSocket error:", error);
            setVoiceStatus("Voice connection failed.");
        };

        voiceSocket.onclose = () => {
            isVoiceConnected = false;

            if (voiceMode) {
                setVoiceStatus("Voice connection closed.");
                stopVoiceMode();
            }
        };

    } catch (error) {
        console.error("Voice connection error:", error);
        setVoiceStatus("Could not connect to Gemini Live.");
        stopVoiceMode();
    }
}


// ================================================
// START MICROPHONE
// ================================================

async function startMicrophone() {
    try {
        microphoneStream = await navigator.mediaDevices.getUserMedia({
            audio: {
                channelCount: 1,
                echoCancellation: true,
                noiseSuppression: true,
                autoGainControl: true
            }
        });

        audioContext = new AudioContext();

        if (audioContext.state === "suspended") {
            await audioContext.resume();
        }

        audioSource = audioContext.createMediaStreamSource(
            microphoneStream
        );

        await audioContext.audioWorklet.addModule(
            "/static/pcm-processor.js"
        );

        processor = new AudioWorkletNode(
            audioContext,
            "pcm-processor"
        );

        processor.port.onmessage = (event) => {
            if (
                !voiceMode ||
                !isVoiceConnected ||
                !voiceSocket ||
                voiceSocket.readyState !== WebSocket.OPEN
            ) {
                return;
            }

            const inputData = event.data;

            const targetLength = Math.floor(
                inputData.length * 16000 / audioContext.sampleRate
            );

            const resampled = new Float32Array(targetLength);

            for (let i = 0; i < targetLength; i++) {
                const sourceIndex = Math.floor(
                    i * audioContext.sampleRate / 16000
                );

                resampled[i] = inputData[sourceIndex] || 0;
            }

            const pcmData = convertToPCM16(resampled);

            voiceSocket.send(JSON.stringify({
                realtimeInput: {
                    audio: {
                        mimeType: "audio/pcm;rate=16000",
                        data: bytesToBase64(
                            new Uint8Array(pcmData.buffer)
                        )
                    }
                }
            }));
        };


        audioSource.connect(processor);
        const muteNode = audioContext.createGain();
        muteNode.gain.value = 0;

        processor.connect(muteNode);
        muteNode.connect(audioContext.destination);

        isMicrophoneActive = true;

        micButton.classList.add("listening");
        setVoiceStatus("Listening... Speak now.");

    } catch (error) {
        console.error("Microphone error:", error);

        setVoiceStatus(
            "Microphone unavailable. Allow microphone access."
        );

        stopVoiceMode();
    }
}

// Store the streaming AI response
let liveAssistantText = "";
let liveAssistantMessageElement = null;
let liveUserText = "";
let isSavingVoiceTurn = false;
let voiceSavePromise = null;

// ================================================
// HANDLE GEMINI RESPONSE
// ================================================

async function saveVoiceTurnToHistory(userText, assistantText) {
    if (isSavingVoiceTurn) return;

    if (!activeConversationId) {
        setVoiceStatus("Please open a conversation first.");
        return;
    }

    isSavingVoiceTurn = true;

    try {
        const response = await fetch("/voice/save", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                conversation_id: activeConversationId,
                user_text: userText,
                assistant_text: assistantText
            })
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Could not save voice conversation.");
        }

        // Display the saved messages in the current chat
        addPlainMessage(userText, "user-message", currentUserName);

        const aiMessage = createMessageElement(
            assistantText,
            "ai-message",
            "AI Assistant"
        );

        chatMessages.appendChild(aiMessage);
        scrollToBottom();

    } catch (error) {
        console.error("Voice history save error:", error);
        setVoiceStatus("Could not save voice conversation.");
    } finally {
        isSavingVoiceTurn = false;
    }
}

async function handleGeminiToolCall(toolCall) {
    const calls = toolCall.functionCalls || [];
    const responses = [];
    for (const fc of calls) {
        if (fc.name === "initiate_team_call") {
            let result = { error: "Unknown error" };
            try {
                const args = fc.args || {};
                const res = await fetch("/api/dynamic-calls", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        member_name: args.member_name,
                        team_name: args.team_name || null,
                        question: args.question,
                        confirmed: args.confirmed,
                        conversation_id: typeof activeConversationId !== "undefined" ? activeConversationId : null,
                    }),
                });
                result = await res.json();
                if (res.ok && result.id && result.status === "initiated") {
                    pollDynamicCallResult(result.id);
                }
            } catch (err) {
                result = { error: "Failed to reach dynamic calling backend." };
            }
            responses.push({
                id: fc.id,
                name: fc.name,
                response: result,
            });
        } else if (fc.name === "list_teams") {
            let result = { error: "Failed to list teams." };
            try {
                const res = await fetch("/api/live/teams");
                result = await res.json();
            } catch (e) {}
            responses.push({ id: fc.id, name: fc.name, response: result });
        } else if (fc.name === "list_team_members") {
            let result = { error: "Failed to list team members." };
            try {
                const team = encodeURIComponent((fc.args || {}).team || "");
                const res = await fetch(`/api/live/teams/members?team=${team}`);
                result = await res.json();
            } catch (e) {}
            responses.push({ id: fc.id, name: fc.name, response: result });
        } else if (fc.name === "lookup_member") {
            let result = { error: "Failed to lookup member." };
            try {
                const q = encodeURIComponent((fc.args || {}).query || "");
                const res = await fetch(`/api/live/members/lookup?query=${q}`);
                result = await res.json();
            } catch (e) {}
            responses.push({ id: fc.id, name: fc.name, response: result });
        } else if (fc.name === "list_announcements") {
            let result = { error: "Failed to list announcements." };
            try {
                const team = encodeURIComponent((fc.args || {}).team || "");
                const qs = team ? `?team=${team}` : "";
                const res = await fetch(`/api/live/announcements${qs}`);
                result = await res.json();
            } catch (e) {}
            responses.push({ id: fc.id, name: fc.name, response: result });
        } else if (fc.name === "list_dynamic_calls") {
            let result = { error: "Failed to list dynamic calls." };
            try {
                const team = encodeURIComponent((fc.args || {}).team || "");
                const qs = team ? `?team=${team}` : "";
                const res = await fetch(`/api/live/dynamic-calls${qs}`);
                result = await res.json();
            } catch (e) {}
            responses.push({ id: fc.id, name: fc.name, response: result });
        }
    }
    if (responses.length > 0 && voiceSocket && voiceSocket.readyState === WebSocket.OPEN) {
        voiceSocket.send(JSON.stringify({
            toolResponse: { functionResponses: responses },
        }));
    }
}

function pollDynamicCallResult(callId) {
    let attempts = 0;
    const timer = setInterval(async () => {
        attempts += 1;
        if (attempts > 24) {
            clearInterval(timer);
            return;
        }
        try {
            const res = await fetch(`/api/dynamic-calls/${callId}`);
            if (!res.ok) return;
            const data = await res.json();
            if (["completed", "failed", "no_answer", "busy"].includes(data.status)) {
                clearInterval(timer);
                if (typeof loadMessages === "function" && typeof activeConversationId !== "undefined" && activeConversationId) {
                    loadMessages(activeConversationId);
                }
                if (voiceSocket && voiceSocket.readyState === WebSocket.OPEN && data.gemini_live_summary) {
                    voiceSocket.send(JSON.stringify({
                        clientContent: {
                            turns: [{ role: "user", parts: [{ text: `System update: ${data.gemini_live_summary}. Please summarize this for the administrator.` }] }],
                            turnComplete: true,
                        },
                    }));
                }
            }
        } catch (e) {
            // ignore transient polling errors
        }
    }, 5000);
}

function handleGeminiMessage(data) {
    if (data.toolCall) {
        handleGeminiToolCall(data.toolCall);
        return;
    }

    const serverContent = data.serverContent;
    if (!serverContent) return;

    // Collect the user's spoken words
    if (serverContent.inputTranscription?.text) {
        liveUserText += serverContent.inputTranscription.text;
    }

    // Collect Gemini's spoken response
    if (serverContent.outputTranscription?.text) {
        liveAssistantText += serverContent.outputTranscription.text;
    }

    // Play Gemini's audio response
    const parts = serverContent.modelTurn?.parts || [];

    parts.forEach((part) => {
        if (part.inlineData?.data) {
            playGeminiAudio(part.inlineData.data);
        }
    });

    if (serverContent.interrupted) {
        stopSpeaking();
    }

    // Save both transcriptions when the turn finishes
    if (serverContent.turnComplete) {
        const userText = liveUserText.trim();
        const assistantText = liveAssistantText.trim();

        // Reset buffers for the next conversation turn
        liveUserText = "";
        liveAssistantText = "";

        if (userText && assistantText) {
            saveVoiceTurnToHistory(userText, assistantText);
        }

        setVoiceStatus("Listening... Speak whenever you're ready.");
    }
}


// ================================================
// PLAY GEMINI AUDIO
// ================================================

function playGeminiAudio(base64Audio) {
    if (!audioContext) {
        return;
    }

    const bytes = base64ToBytes(base64Audio);
    const pcmData = new Int16Array(
        bytes.buffer,
        bytes.byteOffset,
        Math.floor(bytes.byteLength / 2)
    );

    const audioBuffer = audioContext.createBuffer(
        1,
        pcmData.length,
        24000
    );

    const channel = audioBuffer.getChannelData(0);

    for (let i = 0; i < pcmData.length; i++) {
        channel[i] = pcmData[i] / 32768;
    }

    const source = audioContext.createBufferSource();

    source.buffer = audioBuffer;
    source.connect(audioContext.destination);

    const startTime = Math.max(
        audioContext.currentTime,
        nextAudioTime
    );

    source.start(startTime);

    voiceScreen.classList.remove("listening");
    voiceScreen.classList.add("speaking");
    voiceStatus.textContent = "AI Assistant is speaking...";

    nextAudioTime = startTime + audioBuffer.duration;

    activeAudioSources.push(source);

    source.onended = () => {
        activeAudioSources = activeAudioSources.filter(
            item => item !== source
        );

        if (activeAudioSources.length === 0 && voiceMode) {
            setVoiceScreenState(
                "listening",
                "Listening... Speak whenever you're ready."
            );
        }
    };
}


// ================================================
// START LISTENING
// ================================================

function startListening() {
    if (!voiceMode) {
        return;
    }

    if (!isVoiceConnected) {
        connectGeminiLive();
    }
}

// ================================================
// COMPATIBILITY WITH EXISTING CHAT CODE
// ================================================

function speakText(text, onDone) {
    if (typeof onDone === "function") {
        onDone();
    }
}

// ================================================
// STOP GEMINI LIVE VOICE MODE
// ================================================

function stopVoiceMode() {
    voiceMode = false;
    lastInputWasVoice = false;
    isVoiceConnected = false;
    isMicrophoneActive = false;

    stopSpeaking();

    if (processor) {
        processor.disconnect();
        processor = null;
    }

    if (audioSource) {
        audioSource.disconnect();
        audioSource = null;
    }

    if (microphoneStream) {
        microphoneStream.getTracks().forEach((track) => {
            track.stop();
        });

        microphoneStream = null;
    }

    if (audioContext) {
        audioContext.close().catch(console.error);
        audioContext = null;
    }

    if (voiceSocket) {
        const socket = voiceSocket;
        voiceSocket = null;

        if (
            socket.readyState === WebSocket.OPEN ||
            socket.readyState === WebSocket.CONNECTING
        ) {
            socket.close();
        }
    }

    if (micButton) {
        micButton.classList.remove("listening");
    }

    messageInput.placeholder = defaultPlaceholder;
}

// ================================================
// MIC BUTTON EVENT
// ================================================

if (micButton) {
    micButton.addEventListener("click", () => {
        if (voiceMode) {
            stopVoiceMode();
            closeVoiceScreen();
            return;
        }

        voiceMode = true;
        voiceMuted = false;

        openVoiceScreen();

        voiceMuteButton.textContent = "🎙";

        micButton.classList.add("listening");

        connectGeminiLive();
    });
}

// MUTE AND UNMUTE
voiceMuteButton.addEventListener("click", () => {
    if (!microphoneStream) return;

    voiceMuted = !voiceMuted;

    microphoneStream.getAudioTracks().forEach(track => {
        track.enabled = !voiceMuted;
    });

    voiceMuteButton.textContent = voiceMuted ? "🔇" : "🎙";

    voiceStatus.textContent = voiceMuted
        ? "Microphone muted"
        : "Listening...";
});

// CLOSE VOICE MODE
voiceCloseButton.addEventListener("click", () => {
    stopVoiceMode();
    closeVoiceScreen();
});

// MENU BUTTON
voiceMenuButton.addEventListener("click", () => {
    stopVoiceMode();
    closeVoiceScreen();
});

// VOICE SETTINGS
voiceSettingsButton.addEventListener("click", () => {
    voiceStatus.textContent =
        "You can speak in English or Tamil.";
});
// ================================================
// CLEAN UP WHEN LEAVING THE PAGE
// ================================================

window.addEventListener("beforeunload", () => {
    stopVoiceMode();
});



// ================================================
// 19. INITIALIZE INPUT
// ================================================

autoResizeInput();
messageInput.focus();


