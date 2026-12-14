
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
    }
});


// ================================================
// 19. INITIALIZE INPUT
// ================================================

autoResizeInput();
messageInput.focus();
