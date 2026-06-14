document.addEventListener('DOMContentLoaded', function() {
    let occupiedSlots = []; // Здесь будут храниться занятые слоты выбранного барбера
    const availableTimes = ['10:00', '11:00', '12:00', '14:00', '15:00', '16:00', '17:00', '18:00', '19:00'];
    let fpInstance = null; // Экземпляр Flatpickr

    // Инициализация datepicker с функцией динамической блокировки дней
    fpInstance = flatpickr("#datepicker", {
        locale: "ru",
        minDate: "today",
        maxDate: new Date().fp_incr(30),
        disable: [
            function(date) {
                // 1. Блокировка воскресений (Вс - выходной)
                if (date.getDay() === 0) return true;

                // Форматируем текущую дату календаря в YYYY-MM-DD локально
                const year = date.getFullYear();
                const month = String(date.getMonth() + 1).padStart(2, '0');
                const day = String(date.getDate()).padStart(2, '0');
                const dateStr = `${year}-${month}-${day}`;

                // 2. Считаем, сколько раз эта дата встречается в занятых слотах барбера
                const bookedHoursCount = occupiedSlots.filter(slot => slot.startsWith(dateStr)).length;

                // Если количество занятых часов равно общему числу рабочих слотов (9), замораживаем весь день
                return bookedHoursCount >= availableTimes.length;
            }
        ],
        onChange: function(selectedDates, dateStr, instance) {
            // Когда дата изменена, заново перерисовываем/фильтруем кнопки времени
            loadTimeSlots(dateStr);
        }
    });
    
    const form = document.getElementById('booking-form');
    
    if (!form) {
        alert("Критическая ошибка: В HTML файле отсутствует элемент с id='booking-form'! Проверьте тег <form>.");
        console.error("Форма с id='booking-form' не найдена в DOM.");
        return; 
    } else {
        console.log("Форма успешно найдена скриптом!", form);
    }

    const steps = document.querySelectorAll('.form-step');
    const nextBtns = document.querySelectorAll('.next-step');
    const prevBtns = document.querySelectorAll('.prev-step');
    let currentStep = 0;
    
    function showStep(stepIndex) {
        steps.forEach((step, index) => {
            step.classList.toggle('active', index === stepIndex);
        });
        currentStep = stepIndex;
    }
    
    nextBtns.forEach(btn => {
        btn.addEventListener('click', function() {
            if (validateStep(currentStep)) {
                // Переход с шага Барбера (шаг 1) на шаг Даты/Времени (шаг 2)
                if (currentStep === 1) { 
                    fetchOccupiedSlots().then(() => {
                        // Обновляем календарь, чтобы он заблокировал полностью занятые дни
                        if (fpInstance) fpInstance.redraw();
                        // Очищаем старые слоты, пока дата не выбрана
                        document.getElementById('time-slots').innerHTML = '<p style="color: #aaa; font-size: 14px;">Сначала выберите дату в календаре</p>';
                        document.getElementById('selected-time').value = '';
                    });
                }
                showStep(currentStep + 1);
            }
        });
    });
    
    prevBtns.forEach(btn => {
        btn.addEventListener('click', function() {
            showStep(currentStep - 1);
        });
    });
    
    function validateStep(stepIndex) {
        if (stepIndex === 0 && !form.querySelector('input[name="service"]:checked')) {
            alert('Выберите услугу'); return false;
        }
        if (stepIndex === 1 && !form.querySelector('input[name="barber"]:checked')) {
            alert('Выберите барбера'); return false;
        }
        if (stepIndex === 2) {
            const dateValue = form.querySelector('#datepicker').value;
            const timeValue = document.getElementById('selected-time').value;
            if (!dateValue || !timeValue) {
                alert('Выберите дату и время'); 
                return false;
            }
        }
        return true;
    }

    // ФУНКЦИЯ ЗАГРУЗКИ ЗАНЯТЫХ СЛОТОВ БАРБЕРА С СЕРВЕРА
    async function fetchOccupiedSlots() {
        const selectedBarberRadio = form.querySelector('input[name="barber"]:checked');
        if (!selectedBarberRadio) return;

        const barberName = selectedBarberRadio.value;

        try {
            const response = await fetch(`/api/get-occupied-slots?barber=${encodeURIComponent(barberName)}`);
            occupiedSlots = await response.json(); // Получаем массив ["2026-06-01 12:00", ...]
            console.log("Занятые слоты мастера:", occupiedSlots);
        } catch (error) {
            console.error("Ошибка при получении слотов:", error);
            occupiedSlots = [];
        }
    }
    
    // ОТРИСОВКА КНОПОК ВРЕМЕНИ С УЧЕТОМ БЛОКИРОВОК
    function loadTimeSlots(selectedDateStr) {
        const timeSlotsContainer = document.getElementById('time-slots');
        const timeInput = document.getElementById('selected-time');
        timeSlotsContainer.innerHTML = '';
        
        if (!selectedDateStr) return;

        availableTimes.forEach(time => {
            const timeSlot = document.createElement('div');
            timeSlot.className = 'time-slot';
            timeSlot.textContent = time;
            
            // Собираем строку для проверки совпадения с БД: "YYYY-MM-DD HH:MM"
            const fullSlotStr = `${selectedDateStr} ${time}`;

            if (occupiedSlots.includes(fullSlotStr)) {
                // Если это время уже занято у мастера — «замораживаем» его карточку
                timeSlot.classList.add('disabled');
                timeSlot.style.opacity = '0.2';
                timeSlot.style.pointerEvents = 'none';
                timeSlot.style.textDecoration = 'line-through';
            } else {
                // Если свободно
                if (timeInput.value === time) {
                    timeSlot.classList.add('selected');
                }

                timeSlot.addEventListener('click', function() {
                    document.querySelectorAll('.time-slot').forEach(slot => slot.classList.remove('selected'));
                    this.classList.add('selected');
                    timeInput.value = time;
                });
            }
            timeSlotsContainer.appendChild(timeSlot);
        });
    }
    
    // ОТПРАВКА НА СЕРВЕР (FLASK) + МОДЕРАЦИЯ КОММЕНТАРИЕВ
    form.addEventListener('submit', function(e) {
        e.preventDefault();
        
        // 1. Клиентская проверка комментариев на нецензурные корни слов перед отправкой
        // Находим textarea (убедись, что в HTML у него имя name="comment" или id="client-comment")
        const commentField = form.querySelector('textarea[name="comment"]') || document.getElementById('client-comment');
        if (commentField) {
            const commentText = commentField.value.toLowerCase().strip ? commentField.value.toLowerCase().strip() : commentField.value.toLowerCase();
            
            // Регулярное выражение, покрывающее ключевые нецензурные основы рунета
            const profanityRegex = /блят|сук|пид|хуй|хуе|нах|член|еба|ебт|заеб|бляд|гандо|шлюх/i;
            
            if (profanityRegex.test(commentText)) {
                alert("Пожалуйста, удалите нецензурные выражения из комментария к записи.");
                return; // Полностью прекращаем отправку формы
            }
        }

        const formData = new FormData(form);

        fetch('/booking.html', {
            method: 'POST',
            body: formData
        })
        .then(response => {
            // Если сервер Flask вернул статус 400 (Bad Request), значит сработал серверный фильтр
            if (response.status === 400) {
                return response.text().then(text => {
                    if (text === "PROFANITY_ERROR") {
                        alert("Ошибка: Ваш комментарий содержит недопустимую лексику. Пожалуйста, отредактируйте текст.");
                    } else {
                        alert("Ошибка валидации: " + text);
                    }
                    throw new Error("Проверка на сервере не пройдена");
                });
            }
            return response.text();
        })
        .then(data => {
            if (data === "SUCCESS") {
                document.getElementById('success-service').textContent = form.querySelector('input[name="service"]:checked').value;
                document.getElementById('success-barber').textContent = form.querySelector('input[name="barber"]:checked').value;
                document.getElementById('success-date').textContent = form.querySelector('#datepicker').value;
                document.getElementById('success-time').textContent = document.getElementById('selected-time').value;

                form.style.display = 'none';
                document.getElementById('booking-success').style.display = 'block';
            } else {
                alert("Ошибка при записи: " + data);
            }
        })
        .catch(error => {
            console.error('Error:', error);
            // Если это не наша кастомная ошибка сервера, выводим общую плашку
            if (error.message !== "Проверка на сервере не пройдена") {
                alert("Произошла ошибка соединения с сервером");
            }
        });
    });
    
    showStep(0);
});