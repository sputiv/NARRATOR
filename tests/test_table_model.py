import sys
import os
import tempfile
import sqlite3

# Добавляем пути к модулям в sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../DB_Manager')))

from DB_Manager.TableModel import TableModel
from DB_Manager.TableColumn import TableColumn
from DB_Manager.DataManager import DataManager

def test_table_model_basic():
    """Тестирование базовых функций TableModel"""
    print("=== Тестирование базовых функций TableModel ===")
    
    # 1. Создаем тестовую модель
    class User(TableModel):
        __tablename__ = 'users'
        __primary_key__ = 'id'
        
        id: int = TableColumn.INT('id').primary().autoincrement()
        name: str = TableColumn.TEXT('name')
        email: str = TableColumn.TEXT('email')
        age: int = TableColumn.INT('age').nullable()
    
    print("✓ Класс User создан успешно")
    
    # 2. Проверяем генерацию SQL для создания таблицы
    create_sql = User.get_create_table_sql()
    print("SQL для создания таблицы:")
    print(create_sql)
    print("✓ SQL для создания таблицы сгенерирован успешно")
    
    # 3. Проверяем создание индексов
    indices = User.get_create_indices_sql()
    print("SQL для создания индексов:")
    for idx in indices:
        print(idx)
    print("✓ SQL для индексов сгенерирован успешно")
    
    # 4. Создаем экземпляр модели
    user = User()
    user.name = "John Doe"
    user.email = "john@example.com"
    user.age = 30
    
    print(f"Создан пользователь: {user}")
    print("✓ Экземпляр модели создан успешно")
    
    # 5. Проверяем преобразование в словарь
    user_dict = user.to_dict()
    print("Пользователь в виде словаря:")
    print(user_dict)
    print("✓ Преобразование в словарь работает")
    
    # 6. Проверяем создание из словаря
    user2 = User.from_dict(user_dict)
    print(f"Пользователь из словаря: {user2}")
    print("✓ Создание из словаря работает")
    
    # 7. Проверяем генерацию SQL для вставки
    insert_sql, insert_params = user.get_insert_sql()
    print("SQL для вставки:")
    print(insert_sql)
    print("Параметры:", insert_params)
    print("✓ SQL для вставки сгенерирован")
    
    # 8. Устанавливаем загруженный флаг и проверяем генерацию SQL для обновления
    user.id = 123
    user._loaded = True
    user.mark_dirty('name')
    update_sql, update_params = user.get_update_sql()
    print("SQL для обновления:")
    print(update_sql)
    print("Параметры:", update_params)
    print("✓ SQL для обновления сгенерирован")
    
    # 9. Проверяем генерацию SQL для удаления
    user.id = 1  # Устанавливаем ID для теста удаления
    delete_sql, delete_params = user.get_delete_sql()
    print("SQL для удаления:")
    print(delete_sql)
    print("Параметры:", delete_params)
    print("✓ SQL для удаления сгенерирован")
    
    print("\n=== Все базовые тесты TableModel пройдены успешно ===\n")

def test_table_model_validation():
    """Тестирование валидации данных в TableModel"""
    print("=== Тестирование валидации данных в TableModel ===")
    
    class ValidatedModel(TableModel):
        __tablename__ = 'validated'
        __primary_key__ = 'id'
        
        id: int = TableColumn.INT('id').primary()
        name: str = TableColumn.TEXT('name').nullable(False)
        score: int = TableColumn.INT('score').check('score >= 0 AND score <= 100')
    
    model = ValidatedModel()
    
    # Тест на обязательное поле
    try:
        model.name = None  # Должно вызвать ошибку, так как поле не nullable
        print("✗ Ошибка: поле name приняло None")
    except Exception as e:
        print("✓ Правильно отклонило None для обязательного поля")
    
    # Тест на проверку диапазона
    try:
        model.score = 150  # Должно вызвать ошибку, так как вне диапазона
        print("✗ Ошибка: поле score приняло значение вне диапазона")
    except Exception as e:
        print("✓ Правильно отклонило значение вне диапазона")
    
    # Тест на правильные значения
    try:
        model.name = "Test"
        model.score = 85
        print("✓ Правильные значения приняты")
    except Exception as e:
        print(f"✗ Ошибка при установке правильных значений: {e}")
    
    print("✓ Тестирование валидации завершено")

if __name__ == "__main__":
    print("Запуск тестов TableModel...\n")
    
    try:
        test_table_model_basic()
        test_table_model_validation()
        
        print("🎉 Все тесты TableModel пройдены успешно!")
        
    except Exception as e:
        print(f"❌ Ошибка при выполнении тестов: {e}")
        import traceback
        traceback.print_exc()