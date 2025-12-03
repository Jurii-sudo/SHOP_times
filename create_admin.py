
#create user_admin for shop

from online_restaurant_db import Session, Users  # імпорт класу Users та сесії

with Session() as session:
    # Перевіряємо, чи Admin вже є
    admin_exists = session.query(Users).filter_by(nickname='Admin').first()
    if not admin_exists:
        new_admin = Users(nickname='Admin', email='admin@example.com')
        new_admin.set_password('123')  # пароль 123
        session.add(new_admin)
        session.commit()
        print("Admin успішно створено!")
    else:
        print("Admin вже існує.")
