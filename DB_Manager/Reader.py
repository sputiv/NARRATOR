import concurrent.futures
import sqlite3
import threading
from contextlib import contextmanager
from typing import Any, Tuple, Optional
import pathlib
from projectLogger import ProjectLogger
import time

class Reader:
    def __init__(self, db_path: str, max_workers: int = 5, connection_timeout: float = 10.0):
        self.db_path: str = db_path
        self.connection_timeout: float = connection_timeout
        self.max_workers: int = max_workers
        self.executor: concurrent.futures.ThreadPoolExecutor = concurrent.futures.ThreadPoolExecutor(
            max_workers=self.max_workers,
            thread_name_prefix=f"db_Reader_{self._get_project_name()}"
        )
        self.thread_local = threading.local()
        self._project_name: str = None
    
    def _get_project_name(self) -> str:
        return pathlib.Path(self.db_path).parent.name
    
    @property
    def project_name(self):
        if self._project_name is None:
            self._project_name = self._get_project_name()
        return self._project_name
    
    def _get_connection(self) -> sqlite3.Connection:
        if not hasattr(self.thread_local, 'connection'):
            conn: sqlite3.Connection = sqlite3.connect(
                self.db_path,
                timeout=self.connection_timeout,
                check_same_thread=False
            )
            conn.execute('PRAGMA journal_mode=WAL')
            conn.execute('PRAGMA synchronous=NORMAL')
            conn.execute('PRAGMA busy_timeout=5000')
            conn.row_factory = sqlite3.Row
            self.thread_local.connection = conn
        return self.thread_local.connection
    
    def _close_connection(self) -> None:
        if hasattr(self.thread_local, 'connection'):
            try:
                self.thread_local.connection.close()
            except:
                pass
            finally:
                if hasattr(self.thread_local, 'connection'):
                    del self.thread_local.connection
    
    @contextmanager
    def _query_context(self):
        conn = self._get_connection()
        try:
            yield conn
        except sqlite3.Error as e:
            ProjectLogger.error(f'[READER | {threading.get_ident()}]: Читатель {self.project_name} столкнулся с ошибкой БД: {e}', self.project_name, e)
            self._close_connection()
            raise
        except Exception as e:
            ProjectLogger.error(f'[READER | {threading.get_ident()}]: Читатель {self.project_name} столкнулся с непредвиденной ошибкой: {e}', self.project_name, e)
            raise
    
    def execute_query(self, query: str, params: Tuple[Any, ...] = None, fetch_all: bool = False, timeout: float = 10.0) -> concurrent.futures.Future:
        def query_task():
            with self._query_context() as conn:
                conn.execute(f"PRAGMA busy_timeout = {int(timeout * 1000)}")
                cursor = conn.cursor()
                cursor.execute(query, params or ())
                if fetch_all:
                    rows = cursor.fetchall()
                    return [dict(row) for row in rows]
                else:
                    row = cursor.fetchone()
                    return dict(row) if row else None
        ProjectLogger.info(f'[READER | {threading.get_ident()}]: Выполняю операцию на чтение: {query, params}', self.project_name)
        return self.executor.submit(query_task)
    
    def execute_query_sync(self, query: str, params: Tuple[Any, ...] = None, fetch_all: bool = False, timeout: float = 10.0) -> Any:
        future = self.execute_query(query, params, fetch_all, timeout)
        try:
            return future.result(timeout=timeout)
        except concurrent.futures.TimeoutError:
            ProjectLogger.error(f'[READER | {threading.get_ident()}]: Время вызова БД истекло в {self.project_name}. Операция не выполнена', self.project_name)
            raise
    
    def shutdown(self):
        """Корректное завершение работы"""
        # Закрываем соединения во всех потоках пула
        def close_connection():
            if hasattr(self.thread_local, 'connection'):
                try:
                    self.thread_local.connection.close()
                except:
                    pass
                finally:
                    if hasattr(self.thread_local, 'connection'):
                        del self.thread_local.connection
        
        # Вызываем закрытие для каждого потока в пуле
        for _ in range(self.max_workers):
            try:
                self.executor.submit(close_connection).result(timeout=5.0)
            except:
                pass  # Игнорируем ошибки при завершении
        
        # Завершаем пул потоков
        self.executor.shutdown(wait=True)
        
        # Закрываем соединение в текущем потоке
        close_connection()
        
        ProjectLogger.info(f'[READER | {threading.get_ident()}]: Читатели {self.project_name} прекратили работу.', self.project_name)