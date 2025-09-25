import os
import sys
import shutil
import time
from pathlib import Path
from typing import Optional

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../DB_Manager')))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../projectLogger')))

from DB_Manager.TableModel import TableModel, ForeignKey
from DB_Manager.TableColumn import TableColumn
from DB_Manager.DataManager import DataManager
from projectLogger import ProjectLogger


# Создаем тестовую модель
class User(TableModel):
    __tablename__ = 'users'
    __primary_key__ = 'id'
    
    id: int = TableColumn.INT('id').primary().autoincrement()
    name: str = TableColumn.TEXT('name').nullable(False).default('Unknown')
    email: str = TableColumn.TEXT('email').unique(True).nullable(False)
    age: Optional[int] = TableColumn.INT('age').nullable().default(None)
    is_active: bool = TableColumn.BOOL('is_active').default(True)

# Создаем тестовую модель с внешним ключом
class Post(TableModel):
    __tablename__ = 'posts'
    __primary_key__ = 'id'
    __foreign_keys__ = [
        ForeignKey(local_col='user_id', ref_table='users', ref_col='id')
    ]
    
    id: int = TableColumn.INT('id').primary().autoincrement()
    user_id: int = TableColumn.INT('user_id').nullable(False)
    title: str = TableColumn.TEXT('title').nullable(False)
    content: str = TableColumn.TEXT('content').nullable(False)

# Функция для очистки тестовых данных
def cleanup_test_data():
    test_dir = Path("appdata/test_project")
    if test_dir.exists():
        shutil.rmtree(test_dir)

# Основная тестовая функция
def test_table_model():
    # Очищаем предыдущие тестовые данные
    cleanup_test_data()
    
    try:
        # Создаем DataManager
        dm = DataManager("test_project")
        
        # Тест 1: Создание таблиц
        print("Тест 1: Создание таблиц")
        
        # Создаем таблицу users
        users_create_sql = User.get_create_table_sql()
        users_indices_sql = User.get_create_indices_sql()
        
        # Создаем таблицу posts
        posts_create_sql = Post.get_create_table_sql()
        posts_indices_sql = Post.get_create_indices_sql()
        
        # Выполняем создание таблиц через Writer
        def create_tables(conn):
            cursor = conn.cursor()
            cursor.execute(users_create_sql)
            for index_sql in users_indices_sql:
                cursor.execute(index_sql)
            
            cursor.execute(posts_create_sql)
            for index_sql in posts_indices_sql:
                cursor.execute(index_sql)
            
            conn.commit()
            return True
        
        dm.writer.enqueue(create_tables, priority=1)
        dm.writer.wait_until_empty()
        print("✓ Таблицы успешно созданы")
        
        # Тест 2: Создание и сохранение объектов
        print("\nТест 2: Создание и сохранение объектов")
        
        # Создаем пользователя
        user = User(dm)
        user.name = "Test User"
        user.email = "test@example.com"
        user.age = 25
        
        # Проверяем __setitem__
        user['is_active'] = True
        
        # Сохраняем пользователя
        user.save()
        dm.writer.wait_until_empty()
        print("✓ Пользователь успешно сохранен")
        
        future = dm.reader.execute_query(
            "SELECT * FROM users ORDER BY id",
            fetch_all=True
        )
        result = future.result(timeout=3.0)
        print(f"Получено записей: {result}")
        for row in result:
            print(f"ID: {row['id']}, Name: {row['name']}, email: {row['email']}, age: {row['age']}")
        
        # Проверяем exists
        exists_future = User.exists(dm, email="test@example.com")
        exists_result = exists_future.result()
        print(f"✓ Проверка существования: {exists_result > 0}")
        
        # Тест 3: Загрузка объекта
        print("\nТест 3: Загрузка объекта")
        
        # Загружаем пользователя
        loaded_user_future = User.load(dm, email="test@example.com")
        loaded_user = loaded_user_future.result()
        
        # Проверяем __getitem__
        print(f"✓ Объект загружен: {loaded_user['name']}")
        print(f"✓ Email через __getitem__: {loaded_user['email']}")
        print(f"✓ Возраст: {loaded_user.age}")
        
        # Тест 4: Обновление объекта
        print("\nТест 4: Обновление объекта")
        
        # Изменяем данные
        loaded_user.age = 26
        loaded_user['name'] = "Updated User"  # Используем __setitem__
        
        # Сохраняем изменения
        loaded_user.save()
        dm.writer.wait_until_empty()
        print("✓ Объект успешно обновлен")
        
        # Обновляем данные из БД
        loaded_user.refresh()
        print(f"✓ Данные обновлены: {loaded_user.name}, возраст {loaded_user.age}")
        
        # Тест 5: Создание поста с внешним ключом
        print("\nТест 5: Создание поста с внешним ключом")
        
        post = Post(dm)
        post.user_id = loaded_user.id
        post.title = "First Post"
        post.content = "This is my first post"
        post.save()
        dm.writer.wait_until_empty()
        print("✓ Пост успешно создан")
        
        # Тест 6: Массовая загрузка
        print("\nТест 6: Массовая загрузка")
        
        # Создаем еще несколько пользователей
        for i in range(3):
            new_user = User(dm)
            new_user.name = f"User {i+1}"
            new_user.email = f"user{i+1}@example.com"
            new_user.age = 20 + i
            new_user.save()
        
        dm.writer.wait_until_empty()
        
        # Загружаем всех пользователей
        all_users_future = User.load_all(dm)
        all_users = all_users_future.result()
        print(f"✓ Загружено пользователей: {len(all_users)}")
        
        # Тест 7: Удаление объекта
        print("\nТест 7: Удаление объекта")
        
        # Проверяем __delitem__
        try:
            del loaded_user['age']  # Удаляем возраст
            print("✓ Возраст удален через __delitem__")
        except ValueError as e:
            print(f"✓ __delitem__ вызвал ожидаемую ошибку: {e}")
        
        # Удаляем пользователя
        loaded_user.delete()
        dm.writer.wait_until_empty()
        print("✓ Пользователь удален")
        
        # Проверяем, что пользователь больше не существует
        exists_future = User.exists(dm, email="test@example.com")
        exists_result = exists_future.result()
        print(f"✓ Пользователь больше не существует: {exists_result == 0}")
        
        # Тест 8: Проверка методов контейнера
        print("\nТест 8: Проверка методов контейнера")
        
        test_user = User(dm)
        test_user.name = "Container Test"
        test_user.email = "container@test.com"
        
        # Проверяем keys()
        print(f"✓ Keys: {list(test_user.keys())}")
        
        # Проверяем values()
        print(f"✓ Values: {test_user.values()}")
        
        # Проверяем items()
        print(f"✓ Items: {test_user.items()}")
        
        # Проверяем __contains__
        print(f"✓ 'name' in user: {'name' in test_user}")
        print(f"✓ 'invalid' in user: {'invalid' in test_user}")
        
        print("\n✓ Все тесты пройдены успешно!")
        
    except Exception as e:
        print(f"✗ Ошибка во время тестирования: {e}")
        import traceback
        traceback.print_exc()
    
    finally:
        # Завершаем работу DataManager
        dm.shutdown()
        ProjectLogger.shutdown()
        
        # Очищаем тестовые данные
        cleanup_test_data()

if __name__ == "__main__":
    test_table_model()