import sys
import pathlib
import logging
from logging.handlers import RotatingFileHandler
from typing import Optional, Dict, Any, Tuple
import threading
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
import queue
import time
import atexit

class ProjectLogger:
    _loggers: Dict[str, Any] = {}
    _lock = threading.RLock()
    _executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ProjectLogger")
    _log_queue = Queue()
    _shutdown_flag = False
    _processor_started = False
    _processor_thread = None
    _atexit_registered = False
    
    def __init__(self, 
                 project_name: str, 
                 log_dir: Optional[str] = None, 
                 max_log_size: int = 18 * 1024 * 1024, 
                 backup_count: int = 10,
                 console_level: int = logging.INFO,
                 file_level: int = logging.DEBUG,
                 enable_console: bool = True,
                 enable_file: bool = True):
        
        self.project_name = project_name
        self.log_dir = log_dir or f'appdata/{project_name}/logs/'
        self.max_log_size = max_log_size
        self.backup_count = backup_count
        self.console_level = console_level
        self.file_level = file_level
        self.enable_console = enable_console
        self.enable_file = enable_file
        
        if project_name not in ProjectLogger._loggers:
            with ProjectLogger._lock:
                if project_name not in ProjectLogger._loggers:
                    pathlib.Path(self.log_dir).mkdir(parents=True, exist_ok=True)
                    self._setup_logger()
                    self._start_async_processor()
        
        # Регистрируем завершение только один раз
        if not ProjectLogger._atexit_registered:
            atexit.register(self.__class__.shutdown)
            ProjectLogger._atexit_registered = True
    
    def _setup_logger(self) -> None:
        logger = logging.getLogger(self.project_name)
        logger.setLevel(logging.DEBUG)
        
        TRACE_LEVEL = 5
        logging.addLevelName(TRACE_LEVEL, "TRACE")
        
        for handler in logger.handlers[:]:
            logger.removeHandler(handler)
        
        formatter = logging.Formatter(
            '%(asctime)s | %(levelname)s | %(name)s::%(processName)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        
        if self.enable_file:
            log_file = pathlib.Path(self.log_dir) / f'{self.project_name}.log'
            file_handler = RotatingFileHandler(
                log_file,
                maxBytes=self.max_log_size,
                backupCount=self.backup_count,
                encoding='utf-8'
            )
            file_handler.setLevel(self.file_level)
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)
        
        if self.enable_console:
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setLevel(self.console_level)
            console_handler.setFormatter(formatter)
            logger.addHandler(console_handler)
        
        logger.propagate = False
        ProjectLogger._loggers[self.project_name] = {
            'logger': logger,
            'instance': self
        }
    
    def _start_async_processor(self):
        if not ProjectLogger._processor_started:
            ProjectLogger._processor_started = True
            ProjectLogger._processor_thread = threading.Thread(
                target=self._process_log_queue,
                name="ProjectLoggerProcessor",
                daemon=False  # Изменено на non-daemon для корректного завершения
            )
            ProjectLogger._processor_thread.start()
    
    def _process_log_queue(self):
        while not ProjectLogger._shutdown_flag or not ProjectLogger._log_queue.empty():
            try:
                log_entry = ProjectLogger._log_queue.get(timeout=1.0)
                if log_entry is None:  # Сигнал завершения
                    ProjectLogger._log_queue.task_done()
                    break
                    
                project_name, level, message, exc_info = log_entry
                logger_info = ProjectLogger._loggers.get(project_name)
                
                if logger_info:
                    try:
                        log_method = getattr(logger_info['logger'], level)
                        if level == 'error' and exc_info:
                            log_method(message, exc_info=exc_info)
                        else:
                            log_method(message)
                    except Exception as e:
                        print(f"ProjectLogger error: {e}, message: {message}")
                
                ProjectLogger._log_queue.task_done()
            except queue.Empty:
                continue
            except Exception as e:
                print(f"ProjectLogger processor error: {e}")
                time.sleep(0.1)
    
    def _log_async(self, level: str, message: str, exc_info: bool = False):
        if ProjectLogger._shutdown_flag:
            self._log_sync(level, message, exc_info)
        else:
            try:
                ProjectLogger._log_queue.put((self.project_name, level, message, exc_info), timeout=1.0)
            except queue.Full:
                self._log_sync(level, f"[QUEUE FULL] {message}", exc_info)
    
    def _log_sync(self, level: str, message: str, exc_info: bool = False):
        logger_info = ProjectLogger._loggers.get(self.project_name)
        if logger_info:
            try:
                log_method = getattr(logger_info['logger'], level)
                if level == 'error' and exc_info:
                    log_method(message, exc_info=exc_info)
                else:
                    log_method(message)
            except Exception as e:
                print(f"ProjectLogger sync error: {e}, message: {message}")
    
    def _info(self, message: str) -> None:
        self._log_async('info', message)
    
    def _debug(self, message: str) -> None:
        self._log_async('debug', message)
    
    def _warning(self, message: str) -> None:
        self._log_async('warning', message)
    
    def _error(self, message: str, exc_info: bool = True) -> None:
        self._log_async('error', message, exc_info)
    
    def _critical(self, message: str) -> None:
        self._log_async('critical', message)
    
    def _trace(self, message: str) -> None:
        self._log_async('trace', message)
    
    @classmethod
    def info(cls, message: str, project_name: str) -> None:
        """Классовый метод для записи информационного сообщения"""
        instance = cls.get_logger(project_name)
        instance._info(message)
    
    @classmethod
    def debug(cls, message: str, project_name: str) -> None:
        """Классовый метод для записи отладочного сообщения"""
        instance = cls.get_logger(project_name)
        instance._debug(message)
    
    @classmethod
    def warning(cls, message: str, project_name: str) -> None:
        """Классовый метод для записи предупреждения"""
        instance = cls.get_logger(project_name)
        instance._warning(message)
    
    @classmethod
    def error(cls, message: str, project_name: str, exc_info: bool = True) -> None:
        """Классовый метод для записи ошибки"""
        instance = cls.get_logger(project_name)
        instance._error(message, exc_info)
    
    @classmethod
    def critical(cls, message: str, project_name: str) -> None:
        """Классовый метод для записи критической ошибки"""
        instance = cls.get_logger(project_name)
        instance._critical(message)
    
    @classmethod
    def trace(cls, message: str, project_name: str) -> None:
        """Классовый метод для записи трассировок и хартбитов"""
        instance = cls.get_logger(project_name)
        instance._trace(message)
    
    @classmethod
    def get_logger(cls, project_name: str, **kwargs) -> 'ProjectLogger':
        """Получение экземпляра логгера для проекта"""
        if project_name not in cls._loggers:
            with cls._lock:
                if project_name not in cls._loggers:
                    return cls(project_name, **kwargs)
        return cls._loggers[project_name]['instance']
    
    @classmethod
    def shutdown(cls):
        if cls._shutdown_flag:
            return
        
        cls._shutdown_flag = True
        
        # Отправляем сигнал завершения
        try:
            cls._log_queue.put_nowait(None)
        except:
            pass
        
        # Ожидаем завершения обработки
        try:
            cls._log_queue.join()
        except Exception as e:
            print(f"Error during log queue join: {e}")
        
        # Завершаем исполнитель
        try:
            cls._executor.shutdown(wait=False)
        except Exception as e:
            print(f"Error during executor shutdown: {e}")
        
        # Ожидаем завершение потока
        if cls._processor_thread is not None:
            cls._processor_thread.join(timeout=5.0)
        
        # Явно закрываем все файловые обработчики
        for logger_info in cls._loggers.values():
            logger = logger_info['logger']
            for handler in logger.handlers:
                if hasattr(handler, 'close'):
                    handler.close()
                logger.removeHandler(handler)
        
        # Очищаем словарь логгеров
        cls._loggers.clear()
        
        # Синхронно обрабатываем оставшиеся сообщения
        while not cls._log_queue.empty():
            try:
                log_entry = cls._log_queue.get_nowait()
                if log_entry is None:
                    continue
                project_name, level, message, exc_info = log_entry
                # Используем базовый логгер для оставшихся сообщений
                basic_logger = logging.getLogger(project_name)
                try:
                    log_method = getattr(basic_logger, level)
                    if level == 'error' and exc_info:
                        log_method(f"[SHUTDOWN] {message}", exc_info=exc_info)
                    else:
                        log_method(f"[SHUTDOWN] {message}")
                except Exception as e:
                    print(f"Shutdown log error: {e}, message: {message}")
                cls._log_queue.task_done()
            except queue.Empty:
                break