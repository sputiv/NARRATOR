import threading
import queue
from typing import Callable, Any, Optional, Tuple
from enum import IntEnum
from dataclasses import dataclass, field
import sqlite3
import time
from projectLogger import ProjectLogger
import pathlib

class Priority(IntEnum):
    CRITICAL = 1
    HIGH = 2
    NORMAL = 3
    LOW = 4

@dataclass(order=True)
class PrioritizedItem:
    priority: int
    timestamp: float = field(compare=False)
    operation: Callable[[sqlite3.Connection], Any] = field(compare=False)
    callback: Optional[Callable[[Any, Exception], None]] = field(compare=False, default=None)
    retries: int = field(compare=False, default=3)
    max_retries: int = field(compare=False, default=3)
    retry_delay: float = field(compare=False, default=1.0)
    id: str = field(compare=False, default_factory=lambda: str(time.time()))

class Writer:
    def __init__(self, db_path: str, max_queue_size: int = 1000):
        self.db_path: str = db_path
        self.queue: queue.PriorityQueue = queue.PriorityQueue(maxsize=max_queue_size)
        self.thread: threading.Thread = threading.Thread(target=self._process_queue)
        self.running: bool = False
        self.connection: sqlite3.Connection = None
        self.lock: threading.Lock = threading.Lock()
        self._project_name: str = None
        
        self.metrics = {
            'processed_count': 0,
            'error_count': 0,
            'retry_count': 0,
            'avg_processing_time': 0.0,
            'max_queue_size_seen': 0
        }
    
    def create_db(self):
        db_path = pathlib.Path(self.db_path)
        if not db_path.exists():
            temp_conn = sqlite3.connect(self.db_path)
            temp_conn.close()
    
    @property
    def project_name(self):
        if not self._project_name:
            self._project_name = pathlib.Path(self.db_path).parent.name
        return self._project_name
    
    def start(self) -> None:
        try:
            ProjectLogger.info(f'[WRITER | {threading.get_ident()}]: Запуск потока Писателя для проекта {self.project_name}', self.project_name)
            
            if not self.running:
                self.running = True
                
                # Пересоздаем поток без daemon=True
                self.thread = threading.Thread(target=self._process_queue, name="WriterThread")
                self.thread.start()
                
                # Небольшая задержка для инициализации потока
                import time
                time.sleep(0.1)
                
                ProjectLogger.info(f'[WRITER | {threading.get_ident()}]: Успешный запуск Писателя для {self.project_name}', self.project_name)
            
        except Exception as e:
            ProjectLogger.critical(f'[WRITER | {threading.get_ident()}]: Критическая ошибка при запуске писателя в проекте {self.project_name}', self.project_name)
            import traceback
            traceback.print_exc()
            # Перезапускаем или предпринимаем другие действия
    
    def stop(self, timeout: float = 30.0) -> bool:
        if not self.running:
            return True
        
        self.running = False
        
        ProjectLogger.info(f'[WRITER | {threading.get_ident()}]: Завершение Писателя для {self.project_name}. Ожидание завершения обработки очереди...', self.project_name)
        processed = self.wait_until_empty()
        
        if self.thread.is_alive():
            self.thread.join(timeout=5.0)
        
        if self.connection:
            try:
                self.connection.close()
            except:
                pass
            self.connection = None
        
        ProjectLogger.info(f'[WRITER | {threading.get_ident()}]: Писатель для {self.project_name} ОСТАНОВЛЕН. Завершено: {processed}', self.project_name)
        return processed
    
    def enqueue(
        self,
        operation: Callable[[sqlite3.Connection], Any],
        priority: Priority = Priority.NORMAL,
        callback: Optional[Callable[[Any, Exception], None]] = None,
        retries: int = 3,
        retry_delay: float = 1.0
    ) -> str:
        if self.queue.full():
            ProjectLogger.warning(f'[WRITER | {threading.get_ident()}]: Очередь Писателя {self.project_name} заполнена. Рассмотрите увеличение max_queue_size', self.project_name)
        
        item = PrioritizedItem(
            priority=priority.value if isinstance(priority, Priority) else priority,
            timestamp=time.time(),
            operation=operation,
            callback=callback,
            max_retries=retries,
            retry_delay=retry_delay
        )
        
        self.queue.put(item)
        return item.id
    
    def _get_connection(self) -> sqlite3.Connection:
        with self.lock:
            if self.connection is None:
                self.create_db()
                self.connection = sqlite3.connect(
                    self.db_path,
                    check_same_thread=False,
                    timeout=30.0
                )
                self.connection.execute('PRAGMA journal_mode=WAL')
                self.connection.execute('PRAGMA synchronous=NORMAL')
                self.connection.execute('PRAGMA busy_timeout=5000')
        return self.connection
    
    def _check_connection(self) -> bool:
        try:
            if self.connection:
                self.connection.execute('SELECT 1').fetchone()
                return True
            return False
        except (sqlite3.Error, sqlite3.OperationalError, sqlite3.DatabaseError):
            ProjectLogger.warning(f'[WRITER | {threading.get_ident()}]: Соединение Писателя с {self.db_path} нарушено. Пересоздаем...', self.project_name)
            try:
                if self.connection:
                    self.connection.close()
            except:
                pass
            self.connection = None
            return False
    
    def _process_queue(self):
        while self.running or not self.queue.empty():
            try:
                if not self.running and self.queue.empty():
                    break
                
                try:
                    item: PrioritizedItem = self.queue.get(timeout=1.0)
                except queue.Empty:
                    continue
                ProjectLogger.info(f'[WRITER | {threading.get_ident()}]: Начинаю обработку запроса: {item}', self.project_name)
                start_time = time.time()
                result = None
                error = None
                
                try:
                    if not self._check_connection():
                        self.connection = self._get_connection()
                    
                    with self.connection:
                        result = item.operation(self.connection)
                
                except Exception as e:
                    error = e
                    self._handle_operation_error(item, e)
                
                finally:
                    if item.callback:
                        try:
                            item.callback(result, error)
                        except Exception as e:
                            ProjectLogger.error(f'[WRITER | {threading.get_ident()}]: Ошибка выполнения коллбэка: {e}', self.project_name, e)
                    
                    self.queue.task_done()
                    processing_time = time.time() - start_time
                    self.metrics['processed_count'] += 1
                    self.metrics['avg_processing_time'] = self.metrics['avg_processing_time'] * 0.9 + processing_time * 0.1
                    
                    if error:
                        self.metrics['error_count'] += 1
                    
                    current_size = self.queue.qsize()
                    if current_size > self.metrics['max_queue_size_seen']:
                        self.metrics['max_queue_size_seen'] = current_size
                        
            except Exception as e:
                self.metrics['error_count'] += 1
                ProjectLogger.error(f'[WRITER | {threading.get_ident()}]: Непредвиденная ошибка Писателя {self.project_name} при обработке очереди: {e}', self.project_name, e)
                time.sleep(1)
    
    def _handle_operation_error(self, item: PrioritizedItem, error: Exception):
        item.retries -= 1
        if item.retries > 0 and self.running:
            ProjectLogger.warning(f'[WRITER | {threading.get_ident()}]: Операция Писателя {self.project_name} провалена. Повторая попытка (Попыток осталось: {item.retries}): {error}', self.project_name)
            
            new_priority = max(Priority.CRITICAL.value, item.priority - 1)
            
            retry_item = PrioritizedItem(
                priority=new_priority,
                timestamp=time.time() + item.retry_delay,
                operation=item.operation,
                callback=item.callback,
                max_retries=item.max_retries,
                retries=item.retries,
                retry_delay=item.retry_delay * 1.5
            )
            
            self.queue.put(retry_item)
        else:
            ProjectLogger.warning(f'[WRITER | {threading.get_ident()}]: Операция Писателя {self.project_name} провалилась после всех {item.max_retries} попыток: {error}', self.project_name)
            if item.callback:
                try:
                    item.callback(None, error)
                except Exception as e:
                    ProjectLogger.error(f'[WRITER | {threading.get_ident()}]: Ошибка выполнения коллбэка: {e}', self.project_name, e)
    
    def wait_until_empty(self) -> bool:
        return self.queue.join()
    
    def get_queue_size(self) -> int:
        return self.queue.qsize()
    
    def get_metrics(self):
        return self.metrics.copy()