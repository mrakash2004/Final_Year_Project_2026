let messageHistory = [];
let messageCount = 0;
const SESSION_ID = 'user_' + Math.random().toString(36).substr(2, 9);
let recognition = null;
let isRecording = false;

// Speech recognition setup
if ('webkitSpeechRecognition' in window || 'SpeechRecognition' in window) {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    recognition = new SpeechRecognition();
    recognition.continuous = false;
    recognition.interimResults = false;
    recognition.lang = 'hi-IN';

    recognition.onresult = (event) => {
        const transcript = event.results[0][0].transcript;
        document.getElementById('msg').value = transcript;
        isRecording = false;
        document.getElementById('voiceBtn').classList.remove('recording');
    };

    recognition.onerror = () => {
        isRecording = false;
        document.getElementById('voiceBtn').classList.remove('recording');
    };

    recognition.onend = () => {
        isRecording = false;
        document.getElementById('voiceBtn').classList.remove('recording');
    };
}

function toggleVoice() {
    if (!recognition) {
        alert('Voice input not supported in your browser');
        return;
    }

    if (isRecording) {
        recognition.stop();
    } else {
        recognition.start();
        isRecording = true;
        document.getElementById('voiceBtn').classList.add('recording');
    }
}

function handleKeyPress(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        sendMessage();
    }
}

function parseFormatting(text) {
    text = text.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
    text = text.replace(/\*(.*?)\*/g, '<em>$1</em>');
    text = text.replace(/`([^`]+)`/g, '<code>$1</code>');
    text = text.replace(/```([\s\S]*?)```/g, '<div class="code-block">$1</div>');
    return text;
}

async function sendMessage() {
    const msgBox = document.getElementById("msg");
    const text = msgBox.value.trim();
    if (!text) return;

    const emptyState = document.querySelector('.empty-state');
    if (emptyState) emptyState.remove();
    document.getElementById('suggestions').style.display = 'none';

    if (messageCount > 0) {
        document.getElementById('contextIndicator').style.display = 'flex';
    }

    addMessage(text, "user");
    msgBox.value = "";

    const sendBtn = document.getElementById('sendBtn');
    sendBtn.disabled = true;
    sendBtn.textContent = 'পাঠানো হচ্ছে...';

    showTypingIndicator();

    const startTime = performance.now(); // ⏱️ NEW: fallback timer

    try {
        const response = await fetch("/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                message: text,
                session_id: SESSION_ID,
                model: "qwen3:4b"
            })
        });

        const data = await response.json();
        removeTypingIndicator();

        // ⏱️ NEW: prefer the backend-measured time, fall back to round-trip time
        const responseTime = (data.response_time !== undefined)
            ? data.response_time
            : Number(((performance.now() - startTime) / 1000).toFixed(2));
        updateResponseTimeBadge(responseTime);

        addMessage(data.reply, "bot", responseTime);

        if (data.message_count) {
            messageCount = data.message_count;
            updateMessageCounter();
        }
    } catch (err) {
        removeTypingIndicator();
        addMessage("❌ Error: Server se connect nahi ho paya. Check if Ollama is running!", "bot");
        console.error(err);
    } finally {
        sendBtn.disabled = false;
        sendBtn.textContent = 'পাঠান 🚀';
    }
}

function addMessage(text, sender, responseTime = null) {
    const chat = document.getElementById("chat");
    const div = document.createElement("div");
    div.className = 'msg ' + sender;

    const contentDiv = document.createElement('div');
    contentDiv.className = 'msg-content';

    if (sender === 'bot') {
        contentDiv.innerHTML = parseFormatting(text);
    } else {
        contentDiv.textContent = text;
    }

    div.appendChild(contentDiv);

    if (sender === 'bot') {
        const actions = document.createElement('div');
        actions.className = 'msg-actions';
        actions.innerHTML = `
            <button class="action-btn" onclick="copyMessage(this)">📋 Copy</button>
            <button class="action-btn" onclick="speakMessage(this)">🔊 Speak</button>
        `;
        div.appendChild(actions);
    }

    const timestamp = document.createElement('span');
    timestamp.className = 'timestamp';
    timestamp.textContent = new Date().toLocaleTimeString('en-IN', {
        hour: '2-digit',
        minute: '2-digit',
        hour12: true
    });
    div.appendChild(timestamp);

    // ⏱️ NEW: show response time next to the timestamp on bot replies
    if (sender === 'bot' && responseTime !== null) {
        const timeTag = document.createElement('span');
        timeTag.className = 'response-time';
        timeTag.textContent = '⏱️ ' + responseTime + 's';
        div.appendChild(timeTag);
    }

    chat.appendChild(div);
    chat.scrollTop = chat.scrollHeight;

    messageHistory.push({ text, sender, timestamp: new Date(), responseTime });
    messageCount++;
    updateMessageCounter();
}

// ⏱️ NEW: updates the small badge in the header with the latest response time
function updateResponseTimeBadge(time) {
    const badge = document.getElementById('responseTimeBadge');
    if (badge) {
        badge.textContent = '⏱️ ' + time + 's';
        badge.style.display = 'inline-block';
    }
}

function copyMessage(btn) {
    const msgContent = btn.closest('.msg').querySelector('.msg-content').innerText;
    navigator.clipboard.writeText(msgContent).then(() => {
        const originalText = btn.textContent;
        btn.textContent = '✅ Copied!';
        setTimeout(() => btn.textContent = originalText, 2000);
    });
}

function speakMessage(btn) {
    const msgContent = btn.closest('.msg').querySelector('.msg-content').innerText;
    const utterance = new SpeechSynthesisUtterance(msgContent);
    utterance.lang = 'hi-IN';
    utterance.rate = 0.9;
    speechSynthesis.speak(utterance);

    const originalText = btn.textContent;
    btn.textContent = '🔊 Speaking...';
    utterance.onend = () => btn.textContent = originalText;
}

function updateMessageCounter() {
    document.getElementById('msgCounter').textContent = '💬 ' + messageCount;
}

function showTypingIndicator() {
    const chat = document.getElementById("chat");
    const indicator = document.createElement("div");
    indicator.className = "typing-indicator";
    indicator.id = "typing";
    indicator.innerHTML = '<div class="typing-dot"></div><div class="typing-dot"></div><div class="typing-dot"></div>';
    chat.appendChild(indicator);
    chat.scrollTop = chat.scrollHeight;
}

function removeTypingIndicator() {
    const indicator = document.getElementById("typing");
    if (indicator) indicator.remove();
}

function useSuggestion(text) {
    document.getElementById("msg").value = text;
    sendMessage();
}

async function clearChat() {
    if (confirm('Kya aap puri conversation clear karna chahte hain?')) {
        try {
            await fetch('/clear-history?session_id=' + SESSION_ID, { method: 'POST' });

            const chat = document.getElementById("chat");
            chat.innerHTML = '<div class="empty-state"><div class="empty-state-icon">🇮🇳</div><div class="empty-state-text">Namaste! BongAI se baat karein</div><div class="empty-state-subtext">Type in any language - Hindi, English, Bengali, ya koi bhi mix!</div></div>';
            messageHistory = [];
            messageCount = 0;
            updateMessageCounter();
            document.getElementById('suggestions').style.display = 'flex';
            document.getElementById('contextIndicator').style.display = 'none';

            // ⏱️ NEW: reset the response time badge
            const badge = document.getElementById('responseTimeBadge');
            if (badge) badge.style.display = 'none';
        } catch (err) {
            console.error('Clear failed:', err);
        }
    }
}

function exportChat() {
    if (messageHistory.length === 0) {
        alert('Koi messages nahi hain export karne ke liye!');
        return;
    }

    let exportText = '=== BongAI Chat Export ===\n';
    exportText += 'Session: ' + SESSION_ID + '\n';
    exportText += 'Date: ' + new Date().toLocaleString('en-IN') + '\n';
    exportText += 'Total Messages: ' + messageCount + '\n\n';
    exportText += '========================================\n\n';

    messageHistory.forEach((msg) => {
        const time = new Date(msg.timestamp).toLocaleTimeString('en-IN');
        const sender = msg.sender === 'user' ? 'You' : 'BongAI';
        exportText += '[' + time + '] ' + sender + ':\n' + msg.text + '\n\n';
    });

    const blob = new Blob([exportText], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'BongAI-chat-' + Date.now() + '.txt';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
}

async function showStats() {
    const modal = document.getElementById('statsModal');
    const content = document.getElementById('statsContent');

    try {
        const response = await fetch('/stats');
        const data = await response.json();

        const userMessages = messageHistory.filter(m => m.sender === 'user').length;
        const botMessages = messageHistory.filter(m => m.sender === 'bot').length;

        const botTexts = messageHistory.filter(m => m.sender === 'bot').map(m => m.text);
        const avgLength = botTexts.length > 0
            ? Math.round(botTexts.reduce((sum, text) => sum + text.length, 0) / botTexts.length)
            : 0;

        content.innerHTML = '<div style="line-height: 2;"><strong>📊 Current Session:</strong><br>💬 Total: ' + messageCount + '<br>👤 Your Messages: ' + userMessages + '<br>🤖 Bot Responses: ' + botMessages + '<br>📝 Avg Length: ' + avgLength + ' chars<br><br><strong>🌐 Global Stats:</strong><br>🔢 Sessions: ' + data.total_sessions + '<br>💭 All Messages: ' + data.total_messages + '</div>';

        modal.classList.add('active');
    } catch (err) {
        content.innerHTML = '<p style="color: #ff6b35;">Error loading stats!</p>';
        modal.classList.add('active');
    }
}

function closeModal(modalId) {
    document.getElementById(modalId).classList.remove('active');
}

function toggleTheme() {
    document.body.classList.toggle('light-theme');

    const isLight = document.body.classList.contains('light-theme');
    localStorage.setItem('theme', isLight ? 'light' : 'dark');

    const themeBtns = document.querySelectorAll('.icon-btn');
    const themeBtn = themeBtns[themeBtns.length - 1];
    themeBtn.textContent = isLight ? '☀️' : '🌙';
}

// Close modal on outside click
window.onclick = function (event) {
    const modals = document.querySelectorAll('.modal');
    modals.forEach(modal => {
        if (event.target === modal) {
            modal.classList.remove('active');
        }
    });
}

// Keyboard shortcuts
document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
        e.preventDefault();
        document.getElementById('msg').focus();
    }

    if ((e.ctrlKey || e.metaKey) && e.key === 'e') {
        e.preventDefault();
        exportChat();
    }
});

// Load saved theme on startup
window.addEventListener('DOMContentLoaded', () => {
    const savedTheme = localStorage.getItem('theme');
    if (savedTheme === 'light') {
        document.body.classList.add('light-theme');
        const themeBtns = document.querySelectorAll('.icon-btn');
        const themeBtn = themeBtns[themeBtns.length - 1];
        themeBtn.textContent = '☀️';
    }

    console.log('✅ BongAI loaded successfully! 🇮🇳');
    console.log('📱 Session ID:', SESSION_ID);
    console.log('💡 Tip: Press Ctrl+K to focus input, Ctrl+E to export chat');
});