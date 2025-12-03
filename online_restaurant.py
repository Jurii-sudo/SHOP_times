from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_login import login_required, current_user, login_user, logout_user, LoginManager
from online_restaurant_db import Session, Users, Menu, Orders, Reservation
from datetime import datetime
from geopy.distance import geodesic
import os
import uuid
import secrets

app = Flask(__name__)

RESTAURANT_COORDS = (50.4501, 30.5234)
BOOKING_RADIUS_KM = 20
TABLE_NUM = {
    "1-2": 10,
    "3-4": 8,
    "4+": 4
}

FILES_PATH = 'static/menu'

app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
app.config['MAX_FORM_MEMORY_SIZE'] = 1024 * 1024
app.config['MAX_FORM_PARTS'] = 500
app.config['SESSION_COOKIE_SAMESITE'] = 'Strict'
app.config['SECRET_KEY'] = '#cv)3v7w$*s3fk;5c!@y0?:?№3"9)#'

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'


@login_manager.user_loader
def load_user(user_id):
    with Session() as session:
        user = session.query(Users).filter_by(id=user_id).first()
        if user:
            return user


@app.after_request
def apply_csp(response):
    nonce = secrets.token_urlsafe(16)
    csp = (
        f"default-src 'self'; "
        f"script-src 'self' 'nonce-{nonce}'; "
        f"style-src 'self'; "
        f"frame-ancestors 'none'; "
        f"base-uri 'self'; "
        f"form-action 'self'"
    )
    response.headers["Content-Security-Policy"] = csp
    response.set_cookie('nonce', nonce)
    return response


@app.route('/')
@app.route('/home')
def home():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return render_template('home.html')


@app.route("/register", methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        if request.form.get("csrf_token") != session["csrf_token"]:
            return "Запит заблоковано!", 403
        nickname = request.form['nickname']
        email = request.form['email']
        password = request.form['password']

        with Session() as cursor:
            if cursor.query(Users).filter_by(email=email).first() or cursor.query(Users).filter_by(
                    nickname=nickname).first():
                flash('Користувач з таким email або нікнеймом вже існує!', 'danger')
                return render_template('register.html', csrf_token=session["csrf_token"])

            new_user = Users(nickname=nickname, email=email)
            new_user.set_password(password)
            cursor.add(new_user)
            cursor.commit()
            cursor.refresh(new_user)
            login_user(new_user)
            return redirect(url_for('home'))
    return render_template('register.html', csrf_token=session["csrf_token"])


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == 'POST':
        if request.form.get("csrf_token") != session["csrf_token"]:
            return "Запит заблоковано!", 403

        nickname = request.form['nickname']
        password = request.form['password']

        with Session() as cursor:
            user = cursor.query(Users).filter_by(nickname=nickname).first()
            if user and user.check_password(password):
                login_user(user)
                return redirect(url_for('home'))

            flash('Неправильний nickname або пароль!', 'danger')

    return render_template('login.html', csrf_token=session["csrf_token"])


@app.route("/add_position", methods=['GET', 'POST'])
@login_required
def add_position():
    if current_user.nickname != 'Admin':
        return redirect(url_for('home'))

    if request.method == "POST":
        if request.form.get("csrf_token") != session["csrf_token"]:
            return "Запит заблоковано!", 403

        name = request.form['name']
        file = request.files.get('img')
        ingredients = request.form['ingredients']
        description = request.form['description']
        price = request.form['price']
        weight = request.form['weight']

        if not file or not file.filename:
            return 'Файл не вибрано або завантаження не вдалося'

        unique_filename = f"{uuid.uuid4()}_{file.filename}"
        output_path = os.path.join('static/menu', unique_filename)

        with open(output_path, 'wb') as f:
            f.write(file.read())

        with Session() as cursor:
            new_position = Menu(name=name, ingredients=ingredients, description=description,
                                price=price, weight=weight, file_name=unique_filename)
            cursor.add(new_position)
            cursor.commit()

        flash('Позицію додано успішно!')

    return render_template('add_position.html', csrf_token=session["csrf_token"])


@app.route('/menu_check', methods=['GET', 'POST'])
@login_required
def menu_check():
    if current_user.nickname != 'Admin':
        return redirect(url_for('home'))

    if request.method == 'POST':
        if request.form.get("csrf_token") != session['csrf_token']:
            return "Запит заблоковано!", 403

        position_id = request.form['pos_id']
        with Session() as cursor:
            position_obj = cursor.query(Menu).filter_by(id=position_id).first()
            if 'change_status' in request.form:
                position_obj.active = not position_obj.active
            elif 'delete_position' in request.form:
                cursor.delete(position_obj)
            cursor.commit()

    with Session() as cursor:
        all_positions = cursor.query(Menu).all()
    return render_template('check_menu.html', all_positions=all_positions, csrf_token=session["csrf_token"])


@app.route('/all_users')
@login_required
def all_users():
    if current_user.nickname != 'Admin':
        return redirect(url_for('home'))

    with Session() as cursor:
        all_users = cursor.query(Users).with_entities(Users.id, Users.nickname, Users.email).all()
    return render_template('all_users.html', all_users=all_users)


@app.route('/menu')
def menu():
    with Session() as session:
        all_positions = session.query(Menu).filter_by(active=True).all()
    return render_template('menu.html', all_positions=all_positions)


@app.route('/position/<name>', methods=['GET', 'POST'])
def position(name):
    with Session() as cursor:
        us_position = cursor.query(Menu).filter_by(active=True, name=name).first()
        if not us_position:
            flash('Страва не знайдена', 'danger')
            return redirect(url_for('menu'))

    if request.method == 'POST':
        if request.form.get("csrf_token") != session.get("csrf_token"):
            return "Запит заблоковано!", 403

        position_name = request.form.get('name') or name
        try:
            position_num = int(request.form.get('num', 1))
        except ValueError:
            position_num = 1

        basket = session.get('basket', {})
        # Збільшуємо кількість, якщо вже є
        if position_name in basket:
            try:
                basket[position_name] = int(basket[position_name]) + position_num
            except Exception:
                basket[position_name] = position_num
        else:
            basket[position_name] = position_num

        session['basket'] = basket
        session.modified = True  # дуже важливо — Flask повинен помітити зміни
        flash('Позицію додано у кошик!')

    return render_template('position.html', csrf_token=session.get("csrf_token"), position=us_position)

@app.route('/test_basket')
def test_basket():
    basket = session.get('basket', {})
    return basket


@app.route('/create_order', methods=['GET', 'POST'])
def create_order():
    basket = session.get('basket')
    if request.method == 'POST':
        if request.form.get("csrf_token") != session["csrf_token"]:
            return "Запит заблоковано!", 403

        if not current_user.is_authenticated:
            flash("Для оформлення замовлення необхідно бути зареєстрованим")
        else:
            if not basket:
                flash("Ваш кошик порожній")
            else:
                with Session() as cursor:
                    new_order = Orders(order_list=basket, order_time=datetime.now(), user_id=current_user.id)
                    cursor.add(new_order)
                    cursor.commit()
                    session.pop('basket')
                    cursor.refresh(new_order)
                    return redirect(f"/my_order/{new_order.id}")

    return render_template('create_order.html', csrf_token=session["csrf_token"], basket=basket)


@app.route('/my_orders')
@login_required
def my_orders():
    # Поточний кошик із сесії
    basket = session.get('basket', {})

    # Підготувати список елементів з кошика у зручному вигляді
    current_items = []
    if basket:
        with Session() as cursor:
            for name, qty in basket.items():
                pos = cursor.query(Menu).filter_by(name=name).first()
                if pos:
                    try:
                        quantity = int(qty)
                    except Exception:
                        quantity = 1
                    current_items.append({
                        'name': pos.name,
                        'price': int(pos.price),
                        'quantity': quantity,
                        'total': int(pos.price) * quantity
                    })

    # Історія замовлень з бази
    with Session() as cursor:
        past_orders = cursor.query(Orders).filter_by(user_id=current_user.id).all()

    return render_template('my_orders.html', current_items=current_items, past_orders=past_orders)


@app.route("/my_order/<int:id>")
@login_required
def my_order(id):
    with Session() as cursor:
        us_order = cursor.query(Orders).filter_by(id=id).first()

        if not us_order or (us_order.user_id != current_user.id and current_user.nickname != 'Admin'):
            flash("Замовлення не знайдено або у вас немає доступу.", "danger")
            return redirect(url_for('my_orders'))

        total_price = sum(int(cursor.query(Menu).filter_by(name=i).first().price) * int(cnt) for i, cnt in
                          us_order.order_list.items())

    return render_template('my_order.html', order=us_order, total_price=total_price)


@app.route('/cancel_order/<int:id>', methods=['POST'])
@login_required
def cancel_order(id):
    if request.form.get("csrf_token") != session["csrf_token"]:
        return "Запит заблоковано!", 403

    with Session() as cursor:
        order = cursor.query(Orders).filter_by(id=id, user_id=current_user.id).first()

        if order:
            cursor.delete(order)
            cursor.commit()
            flash('Замовлення скасовано.', 'success')
        else:
            flash('Не вдалося знайти замовлення або у вас немає прав.', 'danger')

    return redirect(url_for('my_orders'))


@app.route('/reserved', methods=['GET', 'POST'])
@login_required
def reserved():
    message = None
    if request.method == "POST":
        if request.form.get("csrf_token") != session["csrf_token"]:
            return "Запит заблоковано!", 403

        table_type = request.form['table_type']
        reserved_time_start = request.form['time']
        user_latitude = request.form['latitude']
        user_longitude = request.form['longitude']

        if not user_longitude or not user_latitude:
            message = 'Ви не надали інформацію про своє місцезнаходження.'
            return render_template('reserved.html', message=message, csrf_token=session["csrf_token"])

        user_cords = (float(user_latitude), float(user_longitude))
        distance = geodesic(RESTAURANT_COORDS, user_cords).km

        if distance > BOOKING_RADIUS_KM:
            message = f"Ви знаходитеся в {distance:.2f} км від нас. Це за межами зони бронювання."
            return render_template('reserved.html', message=message, csrf_token=session["csrf_token"])

        with Session() as cursor:
            reserved_check = cursor.query(Reservation).filter_by(type_table=table_type).count()
            user_reserved_check = cursor.query(Reservation).filter_by(user_id=current_user.id).first()

            if user_reserved_check:
                message = 'Можна мати лише одну активну бронь.'
            elif reserved_check >= TABLE_NUM.get(table_type):
                message = 'На жаль, всі столики цього типу наразі заброньовані.'
            else:
                new_reserved = Reservation(type_table=table_type, time_start=reserved_time_start,
                                           user_id=current_user.id)
                cursor.add(new_reserved)
                cursor.commit()
                message = f'Бронь на {reserved_time_start} столика на {table_type} людини успішно створено!'

        return render_template('reserved.html', message=message, csrf_token=session["csrf_token"])

    return render_template('reserved.html', csrf_token=session["csrf_token"], message=message)


@app.route('/reservations_check', methods=['GET', 'POST'])
@login_required
def reservations_check():
    if current_user.nickname != 'Admin':
        return redirect(url_for('home'))

    if request.method == "POST":
        if request.form.get("csrf_token") != session["csrf_token"]:
            return "Запит заблоковано!", 403

        reserv_id = request.form['reserv_id']
        with Session() as cursor:
            reservation = cursor.query(Reservation).filter_by(id=reserv_id).first()
            if reservation:
                cursor.delete(reservation)
                cursor.commit()

    with Session() as cursor:
        all_reservations = cursor.query(Reservation).all()
        return render_template('reservations_check.html', all_reservations=all_reservations,
                               csrf_token=session["csrf_token"])





if __name__ == '__main__':
    app.run(debug=True)