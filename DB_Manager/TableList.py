from .TableModel import TableModel
from typing import Union, Optional, Iterable, Any, Dict, List
from collections.abc import Iterable as ABCIterable

class RecordsList:
    def __init__(self, *args):
        self._records = self._process_args(args)
    
    @property
    def consistent(self) -> bool:
        """
        Проверяет, содержатся ли в списке записи только из одной таблицы.
        Пустой список считается консистентным.
        """
        if len(self._records) == 0:
            return False
        
        return len(self.get_table_classes()) == 1
    
    @property
    def table_class(self) -> Optional[type[TableModel]]:
        """Возвращает класс таблицы, если список консистентен, иначе None"""
        if not self.consistent:
            return None
        return next(iter(self.get_table_classes())) if self._records else None
    
    @property
    def is_empty(self) -> bool:
        """Проверяет, пуст ли список записей"""
        return len(self._records) == 0
    
    @property
    def table_name(self) -> Optional[str]:
        """Возвращает имя таблицы, если список консистентен, иначе None"""
        if not self.consistent:
            return None
        return next(iter(self.get_table_names())) if self._records else None
    
    @property
    def primary_keys(self) -> List[Any]:
        """Возвращает список первичных ключей всех записей"""
        pks = []
        for record in self._records:
            if not record._loaded:
                continue
                
            pk_columns = record.get_primary_key_columns()
            if len(pk_columns) == 1:
                pk_value = getattr(record, pk_columns[0].name)
                if pk_value is not None:
                    pks.append(pk_value)
            elif len(pk_columns) > 1:
                # Для составных ключей возвращаем кортеж значений
                pk_values = tuple(getattr(record, col.name) for col in pk_columns)
                pks.append(pk_values)
        

        return pks
    
    @property
    def has_unsaved_changes(self) -> bool:
        """Проверяет, есть ли в списке записи с несохраненными изменениями"""
        return any(record._dirty for record in self._records)
    
    @property
    def has_deleted(self) -> bool:
        """Проверяет, есть ли в списке записи, помеченные на удаление"""
        return any(record._deleted for record in self._records)
    
    @property
    def loaded_only(self) -> 'RecordsList':
        """Возвращает новый RecordsList только с загруженными записями"""
        return RecordsList(record for record in self._records if record._loaded)
    
    @property
    def dirty_only(self) -> 'RecordsList':
        """Возвращает новый RecordsList только с измененными записями"""
        return RecordsList(record for record in self._records if record._dirty)
    
    @property
    def deleted_only(self) -> 'RecordsList':
        """Возвращает новый RecordsList только с записями, помеченными на удаление"""
        return RecordsList(record for record in self._records if record._deleted)
    
    @property
    def size(self) -> int:
        """Возвращает количество записей в списке (синоним len(self))"""
        return len(self._records)
        
    def _process_args(self, args: tuple) -> list[TableModel]:
        total_list = []
        for arg in args:
            if isinstance(arg, TableModel):
                total_list.append(arg)
            elif isinstance(arg, ABCIterable) and not isinstance(arg, str):
                # Поддержка любых итерируемых объектов (кроме строк)
                for item in arg:
                    if not isinstance(item, TableModel):
                        raise TypeError(f'Элемент {item} имеет тип {type(item)} вместо TableModel!')
                    total_list.append(item)
            else:
                raise TypeError(f'Аргумент {arg} имеет тип {type(arg)} вместо TableModel или итерируемого объекта!')
        return total_list
    
    def get_table_classes(self) -> set[type[TableModel]]:
        """Возвращает множество уникальных классов таблиц в коллекции"""
        return {record.__class__ for record in self._records}
    
    def get_table_names(self) -> set[str]:
        """Возвращает множество уникальных имен таблиц в коллекции"""
        return {record.__tablename__ for record in self._records}
    
    def append(self, record: TableModel) -> None:
        if not isinstance(record, TableModel):
            raise TypeError(f'Объект {record} имеет тип {type(record)} вместо TableModel!')
        self._records.append(record)
    
    def extend(self, records: Iterable[TableModel]) -> None:
        for record in records:
            if not isinstance(record, TableModel):
                raise TypeError(f'Объект {record} имеет тип {type(record)} вместо TableModel!')
            self._records.append(record)
    
    def remove(self, record: TableModel) -> None:
        self._records.remove(record)
    
    def clear(self) -> None:
        self._records.clear()
    
    def to_list(self) -> list[TableModel]:
        return self._records.copy()
    
    def to_dicts(self) -> list[dict[str, Any]]:
        return [rec.to_dict() for rec in self._records]
    
    def group_by_table(self) -> dict[str, 'RecordsList']:
        groups = {}
        
        for record in self._records:
            table_name = record.__tablename__
            if table_name not in groups:
                groups[table_name] = RecordsList()
            groups[table_name].append(record)
        
        return groups
    
    def group_by_class(self) -> dict[type[TableModel], 'RecordsList']:
        """Группирует записи по их классу"""
        groups = {}
        for record in self._records:
            cls = record.__class__
            if cls not in groups:
                groups[cls] = RecordsList()
            groups[cls].append(record)
        return groups
    
    def get_by_pk(self, **ids) -> Optional[TableModel]:
        """Находит запись по первичному ключу. Возвращает первую найденную запись или None."""
        if not ids:
            return None
        
        for record in self._records:
            if not hasattr(record, '__primary_key__'):
                continue
                
            pk_list = record.__primary_key__ if isinstance(record.__primary_key__, list) else [record.__primary_key__]
            
            # Проверяем, что все запрошенные поля PK существуют и совпадают
            match = True
            for pk_field, pk_value in ids.items():
                if pk_field not in pk_list or getattr(record, pk_field, None) != pk_value:
                    match = False
                    break
            
            if match:
                return record
        
        return None
    
    def filter(self, **kwargs) -> 'RecordsList':
        """Фильтрует записи по указанным атрибутам"""
        filtered_records = []
        
        for record in self._records:
            match = True
            for key, value in kwargs.items():
                if not hasattr(record, key) or getattr(record, key) != value:
                    match = False
                    break
            
            if match:
                filtered_records.append(record)
        
        return RecordsList(filtered_records)
    
    def first(self) -> Optional[TableModel]:
        """Возвращает первую запись или None если список пуст"""
        return self._records[0] if self._records else None
    
    def last(self) -> Optional[TableModel]:
        """Возвращает последнюю запись или None если список пуст"""
        return self._records[-1] if self._records else None
    
    def map(self, func: callable) -> list:
        """Применяет функцию ко всем записям и возвращает список результатов"""
        return [func(record) for record in self._records]
    
    def __repr__(self) -> str:
        """Строковое представление объекта"""
        if not self._records:
            return "RecordsList([])"
        
        # Берем первые 3 записи для показа в repr
        sample = self._records[:3]
        sample_repr = ", ".join(repr(record) for record in sample)
        
        if len(self._records) > 3:
            return f"RecordsList([{sample_repr}, ...])"  # {len(self._records)} records"
        else:
            return f"RecordsList([{sample_repr}])"
    
    def __iter__(self):
        return iter(self._records)
    
    def __len__(self) -> int:
        return len(self._records)
    
    def __getitem__(self, index: Union[int, slice]) -> Union[TableModel, 'RecordsList']:
        if isinstance(index, slice):
            return RecordsList(self._records[index])
        return self._records[index]

    def __contains__(self, record: TableModel) -> bool:
        return record in self._records