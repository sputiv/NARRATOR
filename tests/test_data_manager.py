import sys
import os
import pathlib
import sqlite3
import threading
import shutil
import time

# Добавляем пути к модулям в sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../DB_Manager')))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../projectLogger')))

from DB_Manager.DataManager import DataManager
from DB_Manager.Writer import Priority
from projectLogger import ProjectLogger

# Создаем тестовые операции для Writer
def create_test_table(conn):
    conn.execute('''
        CREATE TABLE IF NOT EXISTS test_data (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            value INTEGER,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()

def insert_test_data(conn, name, value):
    conn.execute(
        'INSERT INTO test_data (name, value) VALUES (?, ?)',
        (name, value)
    )
    conn.commit()

def read_test_data(conn):
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM test_data')
    return cursor.fetchall()

# Callback функции для обработки результатов
def success_callback(result, error):
    if error:
        print(f"Ошибка операции: {error}")
    else:
        print("Операция успешно выполнена")

def error_callback(result, error):
    if error:
        print(f"Операция завершилась ошибкой: {error}")
    else:
        print(f"Результат операции: {result}")

def test_data_manager():
    print("=== ТЕСТИРОВАНИЕ DATA MANAGER ===\n")
    
    pathlib.Path(f'appdata/test_project').mkdir(parents=True, exist_ok=True)
    
    # Инициализация DataManager
    try:
        dm = DataManager(
            project_name="test_project",
            max_readers=3,
            readers_timeout=2.0,
            writer_queue_size=100
        )
        print(f"DataManager создан. Путь к БД: {dm.db_path}")
    except Exception as e:
        print(f"Ошибка при создании DataManager: {e}")
        return
    
    # Тестирование создания таблицы
    print("\n1. Создание тестовой таблицы...")
    dm.writer.enqueue(
        operation=create_test_table,
        priority=Priority.CRITICAL,
        callback=success_callback
    )
    
    # Даем время на выполнение операции
    time.sleep(1)
    
    # Тестирование вставки данных
    print("\n2. Вставка тестовых данных...")
    for i in range(5):
        def make_insert_operation(i):
            return lambda conn: insert_test_data(conn, f"test_{i}", i*10)
        
        dm.writer.enqueue(
            operation=make_insert_operation(i),
            priority=Priority.NORMAL,
            callback=success_callback
        )
    
    # Ожидаем обработки очереди
    print("Ожидаем обработки операций записи...")
    dm.writer.wait_until_empty()
    
    # Тестирование чтения данных
    print("\n3. Чтение данных через Reader...")
    try:
        future = dm.reader.execute_query(
            "SELECT * FROM test_data ORDER BY id",
            fetch_all=True
        )
        result = future.result(timeout=3.0)
        print(f"Получено записей: {len(result)}")
        for row in result:
            print(f"ID: {row['id']}, Name: {row['name']}, Value: {row['value']}")
    except Exception as e:
        print(f"Ошибка при чтении данных: {e}")
    
    # Тестирование синхронного чтения
    print("\n4. Синхронное чтение данных...")
    try:
        result = dm.reader.execute_query_sync(
            "SELECT COUNT(*) as count FROM test_data",
            fetch_all=False
        )
        print(f"Всего записей в базе: {result['count']}")
    except Exception as e:
        print(f"Ошибка при синхронном чтении: {e}")
    
    # Тестирование метрик
    print("\n5. Метрики Writer...")
    metrics = dm.writer.get_metrics()
    print(f"Обработано операций: {metrics['processed_count']}")
    print(f"Ошибок: {metrics['error_count']}")
    print(f"Текущий размер очереди: {dm.writer.get_queue_size()}")
    
    # Тестирование корректного завершения
    print("\n6. Завершение работы DataManager...")
    dm.shutdown()
    print("DataManager остановлен")
    
    print("\n=== ТЕСТИРОВАНИЕ ЗАВЕРШЕНО ===")

if __name__ == "__main__":
    # Запуск теста
    test_data_manager()
    
    # Даем время на завершение всех операций
    time.sleep(1)
    
    # Закрываем логгер
    ProjectLogger.shutdown()  # Используем классовый метод shutdown
    
    # Даем дополнительное время на освобождение ресурсов
    time.sleep(1)
    
    # Пытаемся удалить директорию
    direct = pathlib.Path('appdata/test_project')
    if direct.is_dir():
        try:
            # Пытаемся удалить с помощью shutil (более надежно)
            shutil.rmtree(direct, ignore_errors=True)
            print("Директория успешно удалена")
        except Exception as e:
            print(f"Не удалось удалить директорию: {e}")
            print("Возможно, некоторые файлы всё ещё заблокированы")
            
            # Пытаемся удалить только файлы, оставляя директорию
            for file_path in direct.glob('**/*'):
                try:
                    if file_path.is_file():
                        file_path.unlink()
                        print(f"Удален файл: {file_path}")
                except Exception as e:
                    print(f"Не удалось удалить файл {file_path}: {e}")