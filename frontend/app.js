//  SELECIONAR OS ELEMENTOS DO HTML


const themeSelector = document.getElementById("theme-selector");

const taskFormSection = document.getElementById("task-form-section");

const openFormButton = document.getElementById("open-form-button");

const cancelFormButton = document.getElementById("cancel-form-button");

const todayDate = document.getElementById("today-date");


// 7. CONFIGURAÇÃO DA API (guarda o endereco do backend)
const API_URL = "http://127.0.0.1:8000";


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
        reminder_datetime: `${date}T${time}:00`,
        recurrence_type: "none",
        recurrence_interval: 1,
        recurrence_end: null
    };

    try {

        // Enviar os dados para a FastAPI
        const response = await fetch(`${API_URL}/reminders`, {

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
    toast.innerHTML = `
        <span class="toast-icon">${icon}</span>
        <span class="toast-message">${message}</span>
    `;

    // Adicionar a notificação ao ecrã
    toastContainer.appendChild(toast);

    // Remover automaticamente após 4 segundos
    setTimeout(function() {
        toast.remove();
    }, 4000);
}



showToast("Olá! O MeAlembra está a funcionar! ♡");