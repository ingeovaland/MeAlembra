//  SELECIONAR OS ELEMENTOS DO HTML


const themeSelector = document.getElementById("theme-selector");

const taskFormSection = document.getElementById("task-form-section");

const openFormButton = document.getElementById("open-form-button");

const cancelFormButton = document.getElementById("cancel-form-button");

const todayDate = document.getElementById("today-date");


// Supabase Auth manages individual accounts and refreshes the browser session.
const isLocalFrontend = ["localhost", "127.0.0.1"].includes(window.location.hostname)
    && window.location.port !== "8000";
const API_URL = isLocalFrontend ? "http://127.0.0.1:8000" : window.location.origin;
const authScreen = document.getElementById("auth-screen");
const appContainer = document.getElementById("app-container");
const authForm = document.getElementById("auth-form");
const authModeToggle = document.getElementById("auth-mode-toggle");
const authSubmit = document.getElementById("auth-submit");
const authMessage = document.getElementById("auth-message");
const authIntro = document.getElementById("auth-intro");
const accountControls = document.getElementById("account-controls");
const accountEmail = document.getElementById("account-email");
const signOutButton = document.getElementById("sign-out-button");
let authClient = null;
let localMode = false;
let authMode = "signin";
let activeSessionUserId = null;

async function apiFetch(url, options = {}) {
    if (localMode) return fetch(url, options);
    if (!authClient) return new Response(JSON.stringify({ detail: "Auth not initialized" }), { status: 503 });
    let { data: { session } } = await authClient.auth.getSession();
    if (!session) return new Response(JSON.stringify({ detail: "Please sign in" }), { status: 401 });
    const send = (accessToken) => fetch(url, {
        ...options,
        headers: { ...(options.headers || {}), Authorization: `Bearer ${accessToken}` }
    });
    let response = await send(session.access_token);
    if (response.status !== 401) return response;
    const refreshed = await authClient.auth.refreshSession();
    session = refreshed.data.session;
    if (!session) {
        await authClient.auth.signOut();
        return response;
    }
    return send(session.access_token);
}

function showAuthMessage(message, type = "info") {
    authMessage.textContent = message;
    authMessage.dataset.type = type;
}

function setAuthMode(mode) {
    authMode = mode;
    const creating = mode === "signup";
    authSubmit.textContent = creating ? "Criar conta" : "Entrar";
    authModeToggle.textContent = creating ? "Já tenho conta" : "Criar conta";
    authIntro.textContent = creating
        ? "Crie a sua conta para guardar os seus próprios lembretes."
        : "Entre na sua conta para ver os seus lembretes.";
    document.getElementById("auth-password").autocomplete = creating ? "new-password" : "current-password";
    showAuthMessage("");
}

async function showSignedInApp(session) {
    document.body.classList.remove("auth-locked");
    appContainer.setAttribute("aria-hidden", "false");
    authScreen.setAttribute("aria-hidden", "true");
    authScreen.classList.add("hidden");
    appContainer.classList.remove("hidden");
    accountControls.classList.remove("hidden");
    accountEmail.textContent = session.user.email || "Conta MeAlembra";
    if (activeSessionUserId !== session.user.id) {
        activeSessionUserId = session.user.id;
        await loadTasks();
        await checkNotificationEvents();
    }
}

function showSignedOutApp() {
    document.body.classList.add("auth-locked");
    appContainer.setAttribute("aria-hidden", "true");
    authScreen.setAttribute("aria-hidden", "false");
    activeSessionUserId = null;
    appContainer.classList.add("hidden");
    accountControls.classList.add("hidden");
    authScreen.classList.remove("hidden");
}

authModeToggle.addEventListener("click", () => setAuthMode(authMode === "signin" ? "signup" : "signin"));
authForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!authClient) return showAuthMessage("A autenticação ainda não está disponível. Tente novamente.", "error");
    authSubmit.disabled = true;
    showAuthMessage(authMode === "signup" ? "A criar a conta…" : "A iniciar sessão…");
    const email = document.getElementById("auth-email").value.trim();
    const password = document.getElementById("auth-password").value;
    try {
        if (authMode === "signup") {
            const { data, error } = await authClient.auth.signUp({ email, password });
            if (error) throw error;
            if (!data.session) {
                showAuthMessage("Conta criada. Confirme o endereço no email e depois inicie sessão.", "success");
            } else {
                showAuthMessage("Conta criada com sucesso.", "success");
            }
        } else {
            const { error } = await authClient.auth.signInWithPassword({ email, password });
            if (error) throw error;
        }
    } catch (error) {
        showAuthMessage(error.message || "Não foi possível autenticar.", "error");
    } finally {
        authSubmit.disabled = false;
    }
});

signOutButton.addEventListener("click", async () => {
    try {
        const registration = await navigator.serviceWorker?.ready;
        const subscription = await registration?.pushManager?.getSubscription();
        if (subscription) {
            await apiFetch(`${API_URL}/push/subscribe`, { method: "DELETE", headers: { "Content-Type": "application/json" }, body: JSON.stringify(subscription.toJSON()) });
            await subscription.unsubscribe();
        }
    } catch (error) { console.warn("Could not remove push subscription before sign-out", error); }
    if (authClient) await authClient.auth.signOut();
});

async function initializeAuth() {
    try {
        const configResponse = await fetch(`${API_URL}/auth/config`);
        const config = await configResponse.json();
        if (config.local_development) {
            localMode = true;
            activeSessionUserId = "local";
            document.body.classList.remove("auth-locked");
            appContainer.setAttribute("aria-hidden", "false");
            authScreen.classList.add("hidden");
            appContainer.classList.remove("hidden");
            await loadTasks();
            await checkNotificationEvents();
            return;
        }
        if (!configResponse.ok || !config.supabase_url || !config.publishable_key) throw new Error("Supabase Auth não está configurado neste servidor.");
        const { createClient } = await import("https://esm.sh/@supabase/supabase-js@2");
        authClient = createClient(config.supabase_url, config.publishable_key, { auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true } });
        authClient.auth.onAuthStateChange((_event, session) => {
            setTimeout(() => session ? showSignedInApp(session) : showSignedOutApp(), 0);
        });
        const { data: { session } } = await authClient.auth.getSession();
        if (session) await showSignedInApp(session);
        else showSignedOutApp();
    } catch (error) {
        showSignedOutApp();
        showAuthMessage(error.message || "Não foi possível ligar à autenticação.", "error");
    }
}

// CARREGAR TAREFAS DA API
// CARREGAR E APRESENTAR TAREFAS

async function loadTasks() {

    try {

        // Consultar os lembretes guardados na API
        const response = await apiFetch(`${API_URL}/reminders`);

        if (!response.ok) {
            throw new Error("Não foi possível carregar as tarefas divaannn :(.");
        }

        // Converter a resposta para JavaScript
        const tasks = await response.json();

        // Separar tarefas pendentes e concluídas
        const pendingTasks = tasks.filter(task => task.status === "pending");

        const completedTasks = tasks.filter(task => task.status === "completed");

        // Apresentar os cartões
        renderTasks(pendingTasks, completedTasks);

    } catch (error) {

        console.error("Erro ao carregar tarefas:", error);

        showToast("Não foi possível carregar as tarefas divaaaa :(.", "error");

    }

}


/* ==================================
   DESENHAR OS CARTÕES DAS TAREFAS
================================== */

function renderTasks(pendingTasks, completedTasks) {

    const pendingContainer = document.getElementById("pending-tasks");

    const completedContainer = document.getElementById("completed-tasks");

    // Limpar os conteúdos anteriores
    pendingContainer.innerHTML = "";
    completedContainer.innerHTML = "";

    // Apresentar mensagem quando não existem tarefas pendentes
    if (pendingTasks.length === 0) {

        pendingContainer.innerHTML = `
            <p class="empty-message">
                Relaxa diva, não tem nada pendente. Aproveita o dia! ♡
            </p>
        `;

    }

    // Criar um cartão para cada tarefa pendente
    pendingTasks.forEach(function(task) {

        const card = createTaskCard(task);

        pendingContainer.appendChild(card);

    });

    // Apresentar mensagem quando não existem tarefas concluídas
    if (completedTasks.length === 0) {

        completedContainer.innerHTML = `
            <p class="empty-message">
                Ainda não tem tarefas concluídas divaa. ♡
            </p>
        `;

    }

    // Criar um cartão para cada tarefa concluída
    completedTasks.forEach(function(task) {

        const card = createTaskCard(task);

        completedContainer.appendChild(card);

    });

}



/* ==================================
   CRIAR UM CARTÃO INDIVIDUAL
================================== */

function createTaskCard(task) {

    const card = document.createElement("div");

    card.classList.add("task-card");

    // Identificar se a tarefa já foi concluída
    const isCompleted = task.status === "completed";

    // Converter a data e hora
    const reminderDate = new Date(task.reminder_datetime);

    const formattedDate = reminderDate.toLocaleDateString("pt-PT");

    const formattedTime = reminderDate.toLocaleTimeString("pt-PT", {
        hour: "2-digit",
        minute: "2-digit"
    });

    // Criar título
    const title = document.createElement("h3");
    title.textContent = task.title;

    // Criar descrição
    const description = document.createElement("p");
    description.textContent = task.description || "Sem descrição.";

    // Criar data
    const date = document.createElement("span");
    date.textContent = `📅 ${formattedDate}`;

    // Criar hora
    const time = document.createElement("span");
    time.textContent = `🕒 ${formattedTime}`;

    // Criar área dos botões
    const actions = document.createElement("div");
    actions.classList.add("task-actions");

    // Botão para concluir a tarefa
    if (!isCompleted) {

        const completeButton = document.createElement("button");

        completeButton.textContent = "✓ Concluir";

        completeButton.classList.add("complete-button");

        completeButton.addEventListener("click", function() {
            completeTask(task.id);
        });

        actions.appendChild(completeButton);

    }

    // Botão para eliminar a tarefa
    const deleteButton = document.createElement("button");

    deleteButton.textContent = "Eliminar";

    deleteButton.classList.add("delete-button");

    deleteButton.addEventListener("click", function() {
        deleteTask(task.id);
    });

    actions.appendChild(deleteButton);

    // Montar o cartão
    card.appendChild(title);
    card.appendChild(description);
    card.appendChild(date);
    card.appendChild(document.createElement("br"));
    card.appendChild(time);
    card.appendChild(actions);

    return card;
}


/* ==================================
   CONCLUIR UMA TAREFA
================================== */

async function completeTask(taskId) {

    try {

        const response = await apiFetch(
            `${API_URL}/reminders/${taskId}/complete`,
            {
                method: "PATCH"
            }
        );

        if (!response.ok) {
            throw new Error("Não foi possível concluir a tarefa.");
        }

        showToast("Tarefa concluída! Muito bem! ♡", "success");

        // Atualizar os cartões
        await loadTasks();

    } catch (error) {

        console.error("Erro ao concluir tarefa:", error);

        showToast("Não foi possível concluir a tarefa.", "error");

    }

}


/* ==================================
   ELIMINAR UMA TAREFA
================================== */

async function deleteTask(taskId) {

    // Pedir confirmação antes de eliminar
    const confirmed = confirm("Quer mesmo eliminar a tarefa?");

    if (!confirmed) {
        return;
    }

    try {

        const response = await apiFetch(
            `${API_URL}/reminders/${taskId}`,
            {
                method: "DELETE"
            }
        );

        if (!response.ok) {
            throw new Error("Não foi possível eliminar a tarefa.");
        }

        showToast("Tarefa eliminada com sucesso! ♡", "success");

        // Atualizar os cartões
        await loadTasks();

    } catch (error) {

        console.error("Erro ao eliminar tarefa:", error);

        showToast("Não foi possível eliminar a tarefa.", "error");

    }

}




// 8. CRIAR UMA NOVA TAREFA


const taskForm = document.getElementById("task-form");

taskForm.addEventListener("submit", async function(event) {

    // Impedir que o formulário atualize a página
    event.preventDefault();

    // Obter os valores preenchidos pelo utilizador
    const title = document.getElementById("task-title").value.trim();

    const description = document.getElementById("task-description").value.trim();

    const date = document.getElementById("task-date").value;

    const time = document.getElementById("task-time").value;

    // Preparar os dados para enviar à API
    const reminderData = {
        title: title,
        description: description,
        reminder_datetime: new Date(`${date}T${time}:00`).toISOString(),
        recurrence_type: "none",
        recurrence_interval: 1,
        recurrence_end: null
    };

    try {

        // Enviar os dados para a FastAPI
        const response = await apiFetch(`${API_URL}/reminders`, {

            method: "POST",

            headers: {
                "Content-Type": "application/json"
            },

            body: JSON.stringify(reminderData)

        });


        // Verificar se o pedido foi bem-sucedido
        if (!response.ok) {
            throw new Error("Não foi possível criar a tarefa.");
        }

        // Converter a resposta da API para JavaScript
        const result = await response.json();

        console.log("Tarefa criada:", result);

        // Mostrar mensagem personalizada de sucesso
        showToast("Tarefa criada com sucesso! ♡", "success");

        // Limpar o formulário
        taskForm.reset();

        // Fechar o formulário
        taskFormSection.classList.add("hidden");
        await loadTasks();

    } catch (error) {

        console.error("Erro ao criar tarefa:", error);

        // Mostrar mensagem personalizada de erro
        showToast(
            "Não foi possível criar a tarefa divaaaa. Verifica se o servidor está ligado.",
            "error"
        );

    }

});




//  PERSONALIZAÇÃO DOS TEMAS


function changeTheme(theme) {

    document.documentElement.setAttribute("data-theme", theme);

    localStorage.setItem("selectedTheme", theme);

}


// Recuperar o tema guardado no navegador

const savedTheme = localStorage.getItem("selectedTheme") || "beige";

changeTheme(savedTheme);

themeSelector.value = savedTheme;


// Alterar tema quando o utilizador escolhe outro

themeSelector.addEventListener("change", function () {

    changeTheme(themeSelector.value);

});


//  MOSTRAR A DATA ATUAL


function displayTodayDate() {

    const today = new Date();

    const formattedDate = today.toLocaleDateString("pt-PT", {
        weekday: "long",
        day: "numeric",
        month: "long",
        year: "numeric"
    });

    todayDate.textContent = formattedDate;

}

displayTodayDate();


// ABRIR O FORMULÁRIO

openFormButton.addEventListener("click", function () {

    taskFormSection.classList.remove("hidden");

});


// FECHAR O FORMULÁRIO


cancelFormButton.addEventListener("click", function () {

    taskFormSection.classList.add("hidden");

});



// 6. NAVEGAÇÃO ENTRE SECÇÕES


// Selecionar todos os botões da navegação

const navButtons = document.querySelectorAll(".nav-button");


// Identificar as secções da aplicação

const navigationSections = {
    "tasks-section": [
        "welcome-section",
        "create-section",
        "tasks-section"
    ],

    "calendar-section": [
        "calendar-section"
    ],

    "regular-tasks-section": [
        "regular-tasks-section"
    ],

    "completed-section": [
        "completed-section"
    ],

    "statistics-section": [
        "statistics-section"
    ]
};


// Função responsável por mudar de secção

function showSection(sectionId) {

    // Obter todas as secções que podem ser apresentadas

    const allSectionIds = [
        "welcome-section",
        "create-section",
        "tasks-section",
        "calendar-section",
        "regular-tasks-section",
        "completed-section",
        "statistics-section"
    ];

    // Esconder todas as secções

    allSectionIds.forEach(function(id) {

        const section = document.getElementById(id);

        if (section) {
            section.classList.add("hidden");
        }

    });


    // Mostrar as secções correspondentes ao botão escolhido

    const sectionsToShow = navigationSections[sectionId];

    sectionsToShow.forEach(function(id) {

        const section = document.getElementById(id);

        if (section) {
            section.classList.remove("hidden");
        }

    });


    // Fechar o formulário quando mudamos de separador

    taskFormSection.classList.add("hidden");


    // Atualizar o botão ativo

    navButtons.forEach(function(button) {

        button.classList.remove("active");

        if (button.dataset.section === sectionId) {
            button.classList.add("active");
        }

    });

}


// Adicionar o evento de clique aos botões

navButtons.forEach(function(button) {

    button.addEventListener("click", function() {

        const sectionId = button.dataset.section;

        showSection(sectionId);

    });

});


// Iniciar a aplicação na secção Tarefas

showSection("tasks-section");



// SISTEMA DE NOTIFICAÇÕES (TOAST)


function showToast(message, type = "success") {

    const toastContainer = document.getElementById("toast-container");

    // Criar o elemento da notificação
    const toast = document.createElement("div");
    toast.classList.add("toast");

    // Escolher o ícone de acordo com o tipo
    let icon = "♡";

    if (type === "success") {
        icon = "✓";
    } else if (type === "error") {
        icon = "!";
    } else if (type === "warning") {
        icon = "⚠";
    }

    // Criar o conteúdo da notificação
    const iconElement = document.createElement("span");
    iconElement.classList.add("toast-icon");
    iconElement.textContent = icon;

    const messageElement = document.createElement("span");
    messageElement.classList.add("toast-message");
    messageElement.textContent = message;

    toast.append(iconElement, messageElement);

    // Adicionar a notificação ao ecrã
    toastContainer.appendChild(toast);

    // Remover automaticamente após 4 segundos
    setTimeout(function() {
        toast.remove();
    }, 4000);
}



// Initialize Supabase Auth before loading any account data.
initializeAuth();

// Ativar Web Push no dispositivo. No iPhone, a app tem de estar instalada no ecrã principal.
const notificationButton = document.querySelector(".notification-button");
function decodeApplicationServerKey(value) {
    const padded = value.replace(/-/g, "+").replace(/_/g, "/");
    const raw = atob(padded + "=".repeat((4 - padded.length % 4) % 4));
    return Uint8Array.from(raw, (character) => character.charCodeAt(0));
}

if (notificationButton) {
    notificationButton.title = "Ativar ou desativar notificações push";
    notificationButton.addEventListener("click", async function () {
        try {
            if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
                throw new Error("Este navegador não suporta notificações push.");
            }
            const registration = await navigator.serviceWorker.ready;
            let subscription = await registration.pushManager.getSubscription();
            if (subscription) {
                const removed = await apiFetch(`${API_URL}/push/subscribe`, {
                    method: "DELETE",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(subscription.toJSON())
                });
                if (!removed.ok) throw new Error("Não foi possível desativar as notificações no servidor.");
                await subscription.unsubscribe();
                showToast("Notificações push desativadas neste dispositivo.", "success");
                return;
            }

            if (Notification.permission !== "granted") {
                const permission = await Notification.requestPermission();
                if (permission !== "granted") throw new Error("Permita as notificações nas definições do dispositivo.");
            }
            const keyResponse = await apiFetch(`${API_URL}/push/public-key`);
            if (!keyResponse.ok) throw new Error("O servidor ainda não tem as notificações push configuradas.");
            const { public_key: applicationServerKey } = await keyResponse.json();
            subscription = await registration.pushManager.subscribe({
                userVisibleOnly: true,
                applicationServerKey: decodeApplicationServerKey(applicationServerKey)
            });
            const saved = await apiFetch(`${API_URL}/push/subscribe`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(subscription.toJSON())
            });
            if (!saved.ok) {
                await subscription.unsubscribe();
                throw new Error("Não foi possível guardar este dispositivo no servidor.");
            }
            showToast("Notificações push ativadas neste dispositivo. ♡", "success");
        } catch (error) {
            console.error("Falha ao configurar Web Push:", error);
            showToast(error.message || "Não foi possível configurar notificações push.", "warning");
        }
    });
}

let checkingNotifications = false;
async function showSystemNotification(title, body) {
    if (!("Notification" in window) || Notification.permission !== "granted") return false;
    try {
        if ("serviceWorker" in navigator) {
            const registration = await navigator.serviceWorker.ready;
            await registration.showNotification(title, {
                body,
                icon: "/assets/app-icon.svg"
            });
        } else {
            new Notification(title, { body });
        }
        return true;
    } catch (error) {
        console.error("Não foi possível mostrar a notificação do sistema:", error);
        return false;
    }
}

async function checkNotificationEvents() {
    if (!activeSessionUserId || checkingNotifications) return;
    checkingNotifications = true;
    try {
        const response = await apiFetch(`${API_URL}/notification-events/consume`, { method: "POST" });
        if (!response.ok) return;
        const events = await response.json();
        for (const event of events) {
            const body = event.description || "Está na hora do seu lembrete.";
            const shown = await showSystemNotification(`MeAlembra: ${event.title}`, body);
            if (!shown) {
                showToast(`Lembrete: ${event.title} — ${body}`, "warning");
            }
        }
    } catch (error) {
        console.error("Erro ao verificar notificações:", error);
    } finally {
        checkingNotifications = false;
    }
}

checkNotificationEvents();
window.setInterval(checkNotificationEvents, 5000);

if ("serviceWorker" in navigator && window.location.protocol !== "file:") {
    navigator.serviceWorker.register("/service-worker.js").catch((error) => {
        console.error("Não foi possível instalar o modo de aplicação:", error);
    });
}
