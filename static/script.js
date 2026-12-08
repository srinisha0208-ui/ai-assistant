// Grab references to the shell, sidebar controls, chat form, textarea, and message container
const appShell = document.getElementById("app-shell");
const conversationList = document.getElementById("conversation-list");
const newChatButton = document.getElementById("new-chat-button");
const chatForm = document.getElementById("chat-form");
const messageInput = document.getElementById("message-input");
const sendButton = document.getElementById("send-button");
const chatMessages = document.getElementById("chat-messages");

// Track the currently active conversation ID from the server-rendered attribute
let activeConversationId = Number(appShell.dataset.activeConversationId);

/**
 * Scroll the message container smoothly to the newest message at the bottom.
 */
function scrollToBottom() {
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

/**
 * Resize the message textarea to fit its content up to its CSS max-height.
 */
function autoResizeInput() {
    messageInput.style.height = "auto";
    messageInput.style.height = `${messageInput.scrollHeight}px`;
}

/**
 * Copy a string to the clipboard, using a textarea fallback if needed.
 * @param {string} text - Code text to copy.
 */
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

/**
 * Wrap each <pre> code block inside a container and add a "Copy" button.
 * @param {HTMLElement} container - The message bubble element to enhance.
 */
function addCopyButtons(container) {
    const preBlocks = container.querySelectorAll("pre");
    preBlocks.forEach((pre) => {
        // Avoid adding duplicate buttons if already wrapped
        if (pre.parentElement && pre.parentElement.classList.contains("code-block-wrapper")) {
            return;
        }

        const wrapper = document.createElement("div");
        wrapper.className = "code-block-wrapper";

        const copyButton = document.createElement("button");
        copyButton.type = "button";
        copyButton.className = "copy-code-button";
        copyButton.textContent = "Copy";

        copyButton.addEventListener("click", async () => {
            const codeEl = pre.querySelector("code");
            const codeText = codeEl ? codeEl.textContent : pre.textContent;
            try {
                await copyTextToClipboard(codeText);
                copyButton.textContent = "Copied!";
                setTimeout(() => {
                    copyButton.textContent = "Copy";
                }, 1500);
            } catch (err) {
                copyButton.textContent = "Failed";
                setTimeout(() => {
                    copyButton.textContent = "Copy";
                }, 1500);
            }
        });

        // Insert the wrapper around <pre> so the Copy button stays fixed while code scrolls
        pre.parentNode.insertBefore(wrapper, pre);
        wrapper.appendChild(copyButton);
        wrapper.appendChild(pre);
    });
}

/**
 * Render an AI message's Markdown text safely using marked.js and DOMPurify.
 * @param {HTMLElement} element - Target AI message bubble.
 * @param {string} markdownText - Raw Markdown string from the AI.
 */
function renderAiMessage(element, markdownText) {
    if (typeof marked !== "undefined" && typeof DOMPurify !== "undefined") {
        const rawHtml = marked.parse(markdownText, { breaks: true });
        // Always sanitize rendered Markdown HTML before inserting with innerHTML
        const cleanHtml = DOMPurify.sanitize(rawHtml);
        element.innerHTML = cleanHtml;
        addCopyButtons(element);
    } else {
        // Safe plain-text fallback if CDN scripts could not be loaded
        element.textContent = markdownText;
    }
}

/**
 * Create a plain-text message bubble (used for user messages and "Thinking..."),
 * append it to the chat area, and scroll to the bottom.
 * @param {string} text - Plain text content to display.
 * @param {string} className - CSS class determining alignment and style.
 * @returns {HTMLDivElement} The newly created message element.
 */
function addPlainMessage(text, className) {
    const messageDiv = document.createElement("div");
    messageDiv.className = `message ${className}`;
    // User messages must always remain plain text via textContent
    messageDiv.textContent = text;
    chatMessages.appendChild(messageDiv);
    scrollToBottom();
    return messageDiv;
}

/**
 * Highlight the active conversation in the sidebar and update the URL query param.
 * @param {number} conversationId - Active conversation ID.
 */
function setActiveSidebarItem(conversationId) {
    activeConversationId = Number(conversationId);
    appShell.dataset.activeConversationId = String(activeConversationId);

    conversationList.querySelectorAll(".conversation-item").forEach((item) => {
        const isMatch = Number(item.dataset.conversationId) === activeConversationId;
        item.classList.toggle("active", isMatch);
    });

    window.history.replaceState(null, "", `/?conversation_id=${activeConversationId}`);
}

/**
 * Render a list of conversation messages into #chat-messages (or a welcome bubble if empty).
 * @param {Array<{role: string, content: string}>} messages - Messages to render.
 */
function renderMessagesList(messages) {
    chatMessages.innerHTML = "";
    if (!messages || messages.length === 0) {
        const welcome = addPlainMessage(
            "Hello! Ask me a question or tell me what you're working on.",
            "ai-message"
        );
        renderAiMessage(welcome, welcome.textContent);
        return;
    }

    messages.forEach((msg) => {
        if (msg.role === "user") {
            addPlainMessage(msg.content, "user-message");
        } else {
            const aiDiv = document.createElement("div");
            aiDiv.className = "message ai-message";
            renderAiMessage(aiDiv, msg.content);
            chatMessages.appendChild(aiDiv);
        }
    });
    scrollToBottom();
}

/**
 * Build a sidebar list item element for a conversation.
 * @param {number} id - Conversation ID.
 * @param {string} title - Conversation title.
 * @returns {HTMLLIElement} The constructed list item.
 */
function createConversationListItem(id, title) {
    const li = document.createElement("li");
    li.className = "conversation-item";
    li.dataset.conversationId = String(id);

    const selectBtn = document.createElement("button");
    selectBtn.type = "button";
    selectBtn.className = "conversation-select";
    selectBtn.title = title;
    selectBtn.textContent = title;

    const deleteBtn = document.createElement("button");
    deleteBtn.type = "button";
    deleteBtn.className = "conversation-delete";
    deleteBtn.title = "Delete conversation";
    deleteBtn.setAttribute("aria-label", "Delete conversation");
    deleteBtn.textContent = "\u00d7";

    li.appendChild(selectBtn);
    li.appendChild(deleteBtn);
    return li;
}

// Render Markdown and add Copy buttons for saved AI messages loaded on page open
document.querySelectorAll("#chat-messages .ai-message").forEach((element) => {
    renderAiMessage(element, element.textContent);
});
scrollToBottom();

// Handle clicking a conversation or its delete button via event delegation on the sidebar list
conversationList.addEventListener("click", async (event) => {
    const deleteBtn = event.target.closest(".conversation-delete");
    const selectBtn = event.target.closest(".conversation-select");
    const item = event.target.closest(".conversation-item");
    if (!item) {
        return;
    }

    const conversationId = Number(item.dataset.conversationId);

    // Delete conversation after user confirmation
    if (deleteBtn) {
        const confirmed = window.confirm(
            "Delete this conversation? This cannot be undone."
        );
        if (!confirmed) {
            return;
        }

        try {
            const response = await fetch(`/conversations/${conversationId}`, {
                method: "DELETE",
            });
            if (response.redirected) {
                window.location.href = response.url;
                return;
            }
            if (!response.ok) {
                alert("Could not delete conversation. Please try again.");
                return;
            }

            if (conversationId === activeConversationId) {
                // Reload "/" so the server picks the next newest conversation or creates a fresh one
                window.location.href = "/";
            } else {
                item.remove();
            }
        } catch (error) {
            alert("Could not reach the server. Please try again.");
        }
        return;
    }

    // Load the clicked conversation's messages
    if (selectBtn && conversationId !== activeConversationId) {
        try {
            const response = await fetch(`/conversations/${conversationId}`);
            if (response.redirected) {
                window.location.href = response.url;
                return;
            }
            if (!response.ok) {
                alert("Could not load conversation. Please try again.");
                return;
            }
            const data = await response.json();
            setActiveSidebarItem(data.id);
            renderMessagesList(data.messages);
            messageInput.focus();
        } catch (error) {
            alert("Could not reach the server. Please try again.");
        }
    }
});

// Create a brand new conversation when the user clicks "+ New chat"
newChatButton.addEventListener("click", async () => {
    newChatButton.disabled = true;
    try {
        const response = await fetch("/conversations", {
            method: "POST",
        });
        if (response.redirected) {
            window.location.href = response.url;
            return;
        }
        if (!response.ok) {
            alert("Could not create a new chat. Please try again.");
            return;
        }

        const data = await response.json();
        const newItem = createConversationListItem(data.id, data.title);
        conversationList.prepend(newItem);
        setActiveSidebarItem(data.id);
        renderMessagesList([]);
        messageInput.focus();
    } catch (error) {
        alert("Could not reach the server. Please try again.");
    } finally {
        newChatButton.disabled = false;
    }
});

// Auto-resize textarea as the user types
messageInput.addEventListener("input", autoResizeInput);

// Send on Enter; allow Shift+Enter to insert a newline
messageInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        chatForm.requestSubmit();
    }
});

// Handle form submission when the user clicks Send or presses Enter
chatForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const userText = messageInput.value.trim();
    if (!userText) {
        return;
    }

    // Check before sending whether this conversation has no user messages yet (to update its title)
    const isFirstUserMessage =
        chatMessages.querySelectorAll(".user-message").length === 0;

    // Display the user's message as plain text immediately and reset the input box
    addPlainMessage(userText, "user-message");
    messageInput.value = "";
    autoResizeInput();

    // Disable input controls while the reply is streaming
    messageInput.disabled = true;
    sendButton.disabled = true;

    // Show a temporary "Thinking..." bubble on the AI side
    const aiBubble = addPlainMessage("Thinking...", "ai-message thinking");

    try {
        // Send the user's message and active conversation_id to the Flask /chat streaming endpoint
        const response = await fetch("/chat", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({
                message: userText,
                conversation_id: activeConversationId,
            }),
        });

        // If the session expired and Flask redirected to /login, follow the redirect
        if (response.redirected) {
            window.location.href = response.url;
            return;
        }

        if (!response.body) {
            const fallbackText = await response.text();
            aiBubble.classList.remove("thinking");
            renderAiMessage(
                aiBubble,
                fallbackText || "Sorry, I didn't receive a valid response."
            );
            scrollToBottom();
            return;
        }

        // Read the streamed text response chunk by chunk with a ReadableStream reader and TextDecoder
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let accumulatedText = "";

        while (true) {
            const { value, done } = await reader.read();
            if (done) {
                break;
            }

            const chunkText = decoder.decode(value, { stream: true });
            if (chunkText) {
                if (accumulatedText === "") {
                    aiBubble.classList.remove("thinking");
                }
                accumulatedText += chunkText;
                renderAiMessage(aiBubble, accumulatedText);
                scrollToBottom();
            }
        }

        // Flush any remaining buffered bytes from the TextDecoder
        const remainingText = decoder.decode();
        if (remainingText) {
            aiBubble.classList.remove("thinking");
            accumulatedText += remainingText;
            renderAiMessage(aiBubble, accumulatedText);
            scrollToBottom();
        }

        if (!accumulatedText) {
            aiBubble.classList.remove("thinking");
            aiBubble.textContent = "Sorry, I didn't receive a valid response.";
        } else if (response.ok) {
            // Keep the sidebar title and newest-first order in sync with the server
            const activeItem = conversationList.querySelector(
                `.conversation-item[data-conversation-id="${activeConversationId}"]`
            );
            if (activeItem) {
                if (isFirstUserMessage) {
                    const selectBtn = activeItem.querySelector(".conversation-select");
                    const newTitle = userText.slice(0, 40);
                    if (selectBtn) {
                        selectBtn.textContent = newTitle;
                        selectBtn.title = newTitle;
                    }
                }
                conversationList.prepend(activeItem);
            }
        }
    } catch (error) {
        // Handle network or stream reading failures safely as plain text
        aiBubble.classList.remove("thinking");
        aiBubble.textContent =
            "Sorry, could not reach the server. Please try again.";
    } finally {
        // Re-enable the input box and Send button when streaming finishes or errors
        messageInput.disabled = false;
        sendButton.disabled = false;
        messageInput.focus();
        scrollToBottom();
    }
});
