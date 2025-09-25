import pathlib
from typing import Optional
from .Writer import Writer
from .Reader import Reader
from projectLogger import ProjectLogger
import threading

class DataManager:
    def __init__(
        self, 
        project_name: str, 
        max_readers: int = 5, 
        readers_timeout: float = 5.0, 
        writer_queue_size: int = 1000
    ):
        if max_readers < 1:
            ProjectLogger.critical(f'[DATA MANAGER | {threading.get_ident()}]: Инициализация DataManager для БД {self.db_path} невозможно! Некооректное количество max_readers = {max_readers}', self._project_name)
            raise ValueError(f'[DATA MANAGER]: Количество Читателей (max_readers) не может быть менее 1!')
        
        self._project_name: str = project_name
        self._db_path: str = f'appdata/{self._project_name}/gamedata.db'
        db_dir = pathlib.Path(self._db_path).parent
        db_dir.mkdir(parents=True, exist_ok=True)
        
        ProjectLogger.info(f'[DATA MANAGER | {threading.get_ident()}]: Инициализация DataManager для БД: {self.db_path}', self._project_name)
        
        self._max_readers: int = max_readers
        self._readers_timeout: float = readers_timeout
        self._writer_queue_size: int = writer_queue_size
        
        self._writer: Writer = Writer(
            db_path=self._db_path,
            max_queue_size=self._writer_queue_size
        )
        
        self._writer.start()
        
        self._reader: Reader = Reader(
            db_path=self._db_path,
            max_workers=self._max_readers,
            connection_timeout=self._readers_timeout
        )
        ProjectLogger.info(f'[DATA MANAGER | {threading.get_ident()}]: Инициализация DataManager для {self._project_name} прошло успешно!', self._project_name)

    @property
    def db_path(self) -> str:
        return self._db_path
    
    def get_db_path(self) -> pathlib.Path:
        return pathlib.Path(self._db_path)
    
    @property
    def writer(self) -> Writer:
        return self._writer
    
    @property
    def reader(self) -> Reader:
        return self._reader
    
    def shutdown(self):
        try:
            if hasattr(self, '_shutdown_called'):
                return
            self._shutdown_called = True
            
            self._writer.stop()
            self._reader.shutdown()
            ProjectLogger.info(f'[DATA MANAGER | {threading.get_ident()}]: Закрытие DataManager для {self._project_name} прошло успешно!', self._project_name)
        except Exception as e:
            ProjectLogger.critical(f'[DATA MANAGER | {threading.get_ident()}]: При закрытии DataManager для {self._project_name} произошла ошибка: {e}', self._project_name)
        