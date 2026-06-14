from flask import Flask, render_template, request, redirect, url_for, jsonify
from better_profanity import profanity  # Библиотека для цензуры
import mysql.connector
from flask_mail import Mail, Message  # Импорт для работы с почтой
import threading                      # Для фоновой отправки писем без зависания сайта
from datetime import datetime

app = Flask(__name__, template_folder='.', static_folder='.', static_url_path='')

# --- КОНФИГУРАЦИЯ ПОЧТЫ ДЛЯ GMAIL ---
app.config['MAIL_SERVER'] = 'smtp.gmail.com'  # Хост для Gmail
app.config['MAIL_PORT'] = 587                  # Порт TLS
app.config['MAIL_USE_TLS'] = True                 # Переключаемся с SSL на TLS
app.config['MAIL_USE_SSL'] = False
app.config['MAIL_USERNAME'] = 'elenevak@gmail.com'  # Твоя почта Gmail
app.config['MAIL_PASSWORD'] = 'bcydznybtgaczbmv'       # Твой 16-значный пароль
app.config['MAIL_DEFAULT_SENDER'] = ("NOWAY", "elenevak@gmail.com")

mail = Mail(app)

# Конфигурация базы данных
db_config = {
    'host': 'localhost',
    'user': 'root',
    'password': 'maxim2727',
    'database': 'Barbershop'
}

def get_db_connection():
    """Создает подключение к MySQL."""
    return mysql.connector.connect(**db_config)


def send_async_email(app_context, msg):
    """Функция для отправки письма в фоновом потоке."""
    with app_context:
        try:
            mail.send(msg)
            print(f"\n[MAIL SUCCESS] Фоновое письмо успешно отправлено!\n")
        except Exception as mail_error:
            print(f"\n[MAIL ERROR] Ошибка отправки в фоновом режиме: {mail_error}\n")


# --- НАСТРОЙКА ЦЕНЗУРЫ (PROFANITY) ---
profanity.load_censor_words()
# Твой список кастомных стоп-слов (можно дополнять)
custom_bad_words = ['мат1', 'мат2', 'плохоеслово'] 
profanity.add_censor_words(custom_bad_words)


# --- ГЛАВНАЯ СТРАНИЦА ---
@app.route('/')
def index():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM services")
    services = cursor.fetchall()
    cursor.execute("SELECT * FROM barbers")
    barbers = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('index.html', services=services, barbers=barbers)


# --- API ДЛЯ ПОЛУЧЕНИЯ ЗАНЯТЫХ СЛОТОВ НА КАЛЕНДАРЕ ---
@app.route('/api/get-occupied-slots', methods=['GET'])
def get_occupied_slots():
    barber_name = request.args.get('barber')
    if not barber_name:
        return jsonify([])

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    query = """
        SELECT a.app_date 
        FROM appointments a
        JOIN barbers b ON a.barber_id = b.id
        WHERE b.name = %s
    """
    try:
        cursor.execute(query, (barber_name,))
        appointments = cursor.fetchall()
        
        occupied_slots = []
        for app_row in appointments:
            if app_row['app_date']:
                occupied_slots.append(app_row['app_date'].strftime('%Y-%m-%d %H:%M'))
                
        return jsonify(occupied_slots)
    except Exception as e:
        print(f"[API ERROR] Ошибка при получении слотов: {e}")
        return jsonify([]), 500
    finally:
        cursor.close()
        conn.close()


# --- БРОНИРОВАНИЕ С ФИЛЬТРАЦИЕЙ МАТА ---
@app.route('/booking.html', methods=['GET', 'POST'])
def booking():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True, buffered=True)
    
    if request.method == 'POST':
        try:
            name = request.form.get('name')
            phone = request.form.get('phone')
            service = request.form.get('service')
            barber = request.form.get('barber')
            date = request.form.get('date')
            time = request.form.get('time')
            email = request.form.get('email') or request.form.get('user_email') or request.form.get('client_email')
            comment = request.form.get('comment')  # Забираем комментарий, если он есть на фронте

            # --- ПРИМЕНЕНИЕ ЦЕНЗУРЫ ---
            # Если в имени или комментарии будет мат, он автоматически заменится на ****
            if name:
                name = profanity.censor(name)
            if comment:
                comment = profanity.censor(comment)

            # Склеиваем дату и время для корректной записи в MySQL DATETIME
            full_datetime = f"{date} {time}" if time else date

            # 1. Регистрация клиента с сохранением почты.
            cursor.execute("""
                INSERT INTO clients (name, phone, email) 
                VALUES (%s, %s, %s) 
                ON DUPLICATE KEY UPDATE email = VALUES(email), name = VALUES(name)
            """, (name, phone, email))
            conn.commit()
            
            cursor.execute("SELECT id FROM clients WHERE phone = %s", (phone,))
            c_id = cursor.fetchone()['id']

            # 2. Получение ID услуги и барбера
            cursor.execute("SELECT id FROM services WHERE name = %s", (service,))
            s_id = cursor.fetchone()['id']
            
            cursor.execute("SELECT id FROM barbers WHERE name = %s", (barber,))
            b_id = cursor.fetchone()['id']

            # 3. Вставка записи в таблицу appointments (с учетом поля comment)
            # Если структуры для комментария в таблице appointments пока нет, 
            # скрипт запишет его, как только ты добавишь колонку comment в MySQL.
            try:
                cursor.execute("""
                    INSERT INTO appointments (client_id, barber_id, service_id, app_date, comment) 
                    VALUES (%s, %s, %s, %s, %s)
                """, (c_id, b_id, s_id, full_datetime, comment))
            except mysql.connector.Error:
                # Фолбэк на случай, если колонка comment в таблице appointments ещё не создана
                cursor.execute("""
                    INSERT INTO appointments (client_id, barber_id, service_id, app_date) 
                    VALUES (%s, %s, %s, %s)
                """, (c_id, b_id, s_id, full_datetime))
                
            conn.commit()

            # --- ФОНОВАЯ ОТПРАВКА ПИСЬМА КЛИЕНТУ ---
            if email:
                msg = Message(
                    subject="✂️ BarberShop — Ваша запись успешно подтверждена!",
                    recipients=[email.strip()]
                )
                msg.body = f"""Здравствуйте, {name}!

Вы успешно записались в BarberShop. Мы уже ждем вас!

📅 Детали визита:
• Услуга: {service}
• Барбер: {barber}
• Дата: {date}
• Время: {time if time else 'Не указано'}

Если ваши планы изменятся, пожалуйста, свяжитесь с нами по телефону: +375 (29) 123-45-67.
"""
                thr = threading.Thread(target=send_async_email, args=[app.app_context(), msg])
                thr.start()
                print("\n[MAIL INFO] Поток отправки почты запущен. Ответ клиенту отдается немедленно.\n")
            else:
                print("\n[MAIL WARNING] Email не отправлен: поле email оказалось пустым в запросе.\n")

            return "SUCCESS"
            
        except Exception as e:
            conn.rollback()
            print(f"\n[BOOKING ERROR] Ошибка при создании записи: {e}\n")
            return str(e), 500
        finally:
            cursor.close()
            conn.close()

    # GET-запрос страницы
    cursor.execute("SELECT * FROM services")
    s_list = cursor.fetchall()
    cursor.execute("SELECT * FROM barbers")
    b_list = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('booking.html', services=s_list, barbers=b_list)


# --- ПАНЕЛЬ АДМИНИСТРАТОРА ---
@app.route('/admin')
def admin_panel():
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True, buffered=True)
        
        cursor.execute("SELECT * FROM View_FullAppointments")
        appointments = cursor.fetchall()
        
        cursor.execute("SELECT * FROM inventory")
        inventory = cursor.fetchall()

        cursor.execute("SELECT * FROM View_BarberRevenue")
        revenues = cursor.fetchall()
        
        cursor.execute("SELECT * FROM View_SystemLogs")
        logs = cursor.fetchall()

        cursor.execute("SELECT * FROM View_PopularServices")
        pop_services = cursor.fetchall()

        cursor.execute("SELECT * FROM View_ClientActivity")
        top_clients = cursor.fetchall()

        cursor.execute("SELECT * FROM View_BarberWorkload")
        workload = cursor.fetchall()

        cursor.execute("SELECT * FROM View_InventoryAlert")
        alerts = cursor.fetchall()

        cursor.execute("SELECT * FROM View_InventoryValue")
        inv_value = cursor.fetchone()

        cursor.execute("SELECT * FROM View_AvgCheck")
        avg_check = cursor.fetchone()

        cursor.execute("SELECT * FROM View_DailySchedule")
        today_apps = cursor.fetchall()

        cursor.execute("SELECT SUM(price) as total FROM View_FullAppointments")
        total_finance = cursor.fetchone()

        cursor.close()
        conn.close()
        
        return render_template('admin.html', 
                               appointments=appointments, inventory=inventory,
                               revenues=revenues, logs=logs, pop_services=pop_services,
                               top_clients=top_clients, workload=workload, alerts=alerts,
                               inv_value=inv_value, avg_check=avg_check, today_apps=today_apps,
                               total_finance=total_finance)
    except Exception as e:
        print(f"Admin Panel Error: {e}")
        return f"Ошибка загрузки админки: {e}"


# --- УПРАВЛЕНИЕ СКЛАДОМ ---
@app.route('/admin/add-inventory', methods=['POST'])
def add_inventory():
    conn = get_db_connection()
    cursor = conn.cursor(buffered=True)
    try:
        item_name = request.form.get('item_name')
        quantity = request.form.get('quantity')
        price = request.form.get('price')
        
        cursor.callproc('sp_AddInventory', [item_name, quantity, price])
        
        for result in cursor.stored_results():
            pass
            
        conn.commit()
    except Exception as e:
        conn.rollback()
        print(f"Inventory Error: {e}")
    finally:
        cursor.close()
        conn.close()
    return redirect('/admin')


# --- УДАЛЕНИЕ ЗАПИСИ И УВЕДОМЛЕНИЕ ОБ ОТМЕНЕ ---
@app.route('/admin/delete-appointment/<int:app_id>', methods=['POST'])
def delete_appointment(app_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        # 1. Перед удалением вытаскиваем данные записи и email клиента из связанных таблиц
        query_info = """
            SELECT c.email, c.name as client_name, a.app_date, b.name as barber_name, s.name as service_name
            FROM appointments a
            JOIN clients c ON a.client_id = c.id
            JOIN barbers b ON a.barber_id = b.id
            JOIN services s ON a.service_id = s.id
            WHERE a.id = %s
        """
        cursor.execute(query_info, (app_id,))
        appointment_info = cursor.fetchone()

        # 2. Удаляем запись из таблицы appointments
        cursor.execute("DELETE FROM appointments WHERE id = %s", (app_id,))
        conn.commit()

        # 3. Если у клиента есть почта, отправляем уведомление
        if appointment_info and appointment_info['email']:
            email = appointment_info['email'].strip()
            name = appointment_info['client_name']
            barber = appointment_info['barber_name']
            service = appointment_info['service_name']
            
            app_datetime = appointment_info['app_date']
            date_str = app_datetime.strftime('%Y-%m-%d') if app_datetime else "Не указана"
            time_str = app_datetime.strftime('%H:%M') if app_datetime else "Не указано"

            msg = Message(
                subject="🚫 BarberShop — Ваша запись отменена",
                recipients=[email]
            )
            msg.body = f"""Здравствуйте, {name}!

Сообщаем вам, что ваша запись в BarberShop была отменена администратором.

📅 Детали отмененного визита:
• Услуга: {service}
• Барбер: {barber}
• Дата: {date_str}
• Время: {time_str}

Если это произошло по ошибке или вы хотите выбрать другое время, вы можете записаться повторно на нашем сайте или связаться с нами по телефону: +375 (29) 123-45-67.

С уважением, команда BarberShop!
"""
            thr = threading.Thread(target=send_async_email, args=[app.app_context(), msg])
            thr.start()
            print(f"\n[MAIL INFO] Поток отмены записи для {email} запущен успешно.\n")
        else:
            print("\n[MAIL WARNING] Запись успешно удалена, но email клиента пуст — уведомление не отправлено.\n")

    except Exception as e:
        conn.rollback()
        print(f"[ADMIN ERROR] Не удалось провести процедуру удаления/уведомления: {e}")
    finally:
        cursor.close()
        conn.close()
        
    return redirect('/admin')


# --- УДАЛЕНИЕ ТОВАРА ---
@app.route('/admin/delete-inventory/<int:item_id>', methods=['POST'])
def delete_inventory(item_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM inventory WHERE id = %s", (item_id,))
        conn.commit()
    finally:
        cursor.close()
        conn.close()
    return redirect('/admin')


if __name__ == '__main__':
    app.run(debug=True)