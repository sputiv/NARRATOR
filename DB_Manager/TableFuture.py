import concurrent.futures
import asyncio
from .TableModel import TableModel
from .TableList import RecordsList
from typing import TypeVar, Type, Optional, Any, Callable, Generic

T = TypeVar('T', bound=TableModel)

class TableFuture(Generic[T]):
    def __init__(
        self, 
        future: concurrent.futures.Future,
        model_class: Type[T],
        data_manager = None):
        
        self._future: concurrent.futures.Future = future
        self._model_class: Type[T] = model_class
        self._data_manager = data_manager  # Добавляем опциональный data_manager
    
    def result(self, timeout: Optional[float] = None) -> Any:
        result = self._future.result(timeout)
        return self._convert_result(result)
    
    async def async_result(self, timeout: Optional[float] = None) -> Any:
        loop = asyncio.get_event_loop()
        try:
            # Используем run_in_executor для неблокирующего ожидания
            result = await loop.run_in_executor(None, self._future.result, timeout)
            return self._convert_result(result)
        except concurrent.futures.TimeoutError:
            raise TimeoutError("Operation timed out")
    
    def _convert_result(self, result: Any) -> Any:
        return result
    
    def add_done_callback(self, callback: Callable) -> None:
        def callback_wrapper(future: concurrent.futures.Future):
            try:
                converted_result = self._convert_result(future.result())
                callback(converted_result)
            except Exception as e:
                callback(exception=e)
        self._future.add_done_callback(callback_wrapper)
    
    def then(self, callback: Callable[[Any], Any]) -> 'TableFuture':
        """Добавляет callback для преобразования результата"""
        def new_callback(future):
            result = self._convert_result(future.result())
            return callback(result)
        
        return TableFuture(self._future, self._model_class)
    
    def __getattr__(self, name):
        return getattr(self._future, name)
    

class TableListFuture(TableFuture[T]):
    """Обертка для Future, которая преобразует результат в RecordsList"""
    
    def _convert_result(self, result: Any) -> RecordsList:
        """Преобразует список строк в RecordsList с объектами TableModel"""
        if not isinstance(result, list):
            raise ValueError(f"Ожидался список, получен {type(result)}")
        
        # Преобразуем каждую строку в объект модели
        models = []
        for row in result:
            model = self._model_class(self._data_manager)
            for column_name, column in self._model_class.__schema__.items():
                value = row.get(column_name)
                deserialized_value = column.deserialize(value)
                setattr(model, column_name, deserialized_value)
            model._loaded = True
            model._dirty = False
            models.append(model)
        
        return RecordsList(*models)

class TableModelFuture(TableFuture[T]):
    """Обертка для Future, которая преобразует результат в TableModel"""
    
    def _convert_result(self, result: Any) -> Optional[T]:
        """Преобразует строку в объект TableModel или возвращает None"""
        if result is None:
            return None
        
        # Обработка случая, когда результат - словарь (fetch_all=False)
        if isinstance(result, dict):
            row = result
        elif isinstance(result, (list, tuple)) and len(result) > 0:
            # Если результат - список строк, берем первую
            row = result[0]
        else:
            return None
        
        # Преобразуем строку в объект модели
        model = self._model_class(self._data_manager)
        for column_name, column in self._model_class.__schema__.items():
            value = row.get(column_name) if isinstance(row, dict) else row[list(self._model_class.__schema__.keys()).index(column_name)]
            deserialized_value = column.deserialize(value)
            setattr(model, column_name, deserialized_value)
        
        model._loaded = True
        model._dirty = False
        return model

class TableCountFuture(TableFuture[int]):
    """Обертка для Future, которая преобразует результат в count (int)"""
    
    def _convert_result(self, result: Any) -> int:
        """Преобразует результат COUNT-запроса в int"""
        if result is None:
            return 0
        if isinstance(result, dict):
            # Если результат - словарь (возвращается при fetch_all=False)
            return result.get('count', 0)
        if isinstance(result, (list, tuple)) and len(result) > 0:
            return result[0] if isinstance(result[0], int) else result[0][0]
        return 0