import json
import decimal
import datetime
from typing import Any, Callable, Optional, Dict


class TableColumn:
    def __init__(self, name: str):
        self._name: str = name
        
        self._python_type: type = None
        self._type: str = None
        
        self._default: Any = None
        self._fk: str = None
        
        self._autoincrement: bool = False
        self._check: str = None
        self._nullable: bool = True
        self._is_primary: bool = False
        self._is_unique: bool = False
        self._indexed: bool = False
        self._index_name: str = None
        self._collation: str = None
        
        self._comment: str = None
        
        self._serializer: Callable = None
        self._deserializer: Callable = None
    
    def validate(self) -> None:
        """Валидация корректности определения колонки"""
        errors = []
        
        # Проверка первичного ключа
        if self._is_primary:
            if self._nullable:
                errors.append("Первичный ключ не может быть nullable")
            if self._default is not None:
                errors.append("Первичный ключ не может иметь значение по умолчанию")
            if self._autoincrement and self._type != 'INTEGER':
                errors.append("Автоинкремент возможен только для INTEGER колонок")
        
        # Проверка автоинкремента
        if self._autoincrement and not self._is_primary:
            errors.append("Автоинкремент возможен только для первичных ключей")
        
        # Проверка уникальности
        if self._is_unique and self._is_primary:
            errors.append("Колонка не может быть одновременно PRIMARY KEY и UNIQUE")
        
        if errors:
            raise ValueError(f"Некорректное определение колонки '{self._name}': {', '.join(errors)}")
    
    def validate_value(self, value: Any) -> bool:
        """Проверяет, соответствует ли значение типу колонки и ограничениям"""
        if value is None:
            return self._nullable or self._autoincrement
        
        if self._python_type and not isinstance(value, self._python_type):
            try:
                value = self.convert_value(value)
            except (ValueError, TypeError):
                return False
        
        # Проверка ограничений CHECK (если есть)
        if self._check:
            # Здесь можно добавить простую проверку ограничений
            # Для сложных проверок потребуется более продвинутая реализация
            pass
        
        return True
    
    def convert_value(self, value: Any) -> Any:
        if value is None:
            if not self._nullable and not self._autoincrement:
                raise ValueError(f'Колонка {self._name} не может быть NULL')
            return None
        
        # Если значение уже правильного типа, возвращаем его
        if self._python_type and isinstance(value, self._python_type):
            return value
        
        # Если есть десериализатор, используем его
        if self._deserializer is not None:
            try:
                return self._deserializer(value)
            except Exception as e:
                raise ValueError(f"Не удалось десериализовать значение {value} для колонки {self._name}: {e}")
        
        # Пытаемся привести к типу с помощью конструктора
        if self._python_type is not None:
            try:
                return self._python_type(value)
            except (ValueError, TypeError) as e:
                raise ValueError(f"Не удалось преобразовать значение {value} к типу {self._python_type} для колонки {self._name}: {e}")
        
        return value
    
    def to_sql(self) -> str:
        """Генерация SQL-определения колонки для SQLite"""
        self.validate()
        
        # Для автоинкрементных колонок не используем этот метод
        if self._autoincrement:
            raise ValueError("Для автоинкрементных колонок используется специальная обработка в TableModel")
        
        parts = [f'"{self._name}"', self._type]
        
        if not self._nullable:
            parts.append("NOT NULL")
        
        if self._is_unique and not self._is_primary:
            parts.append("UNIQUE")
        
        if self._default is not None:
            # Обработка специальных значений по умолчанию для SQLite
            if self._default == "CURRENT_TIMESTAMP":
                default_value = "CURRENT_TIMESTAMP"
            elif callable(self._default):
                default_value = self._default()
            else:
                default_value = self._default
                
            # Экранирование значений для SQLite
            if isinstance(default_value, str) and default_value != "CURRENT_TIMESTAMP":
                default_value = f"'{default_value.replace("'", "''")}'"
            elif isinstance(default_value, (datetime.datetime, datetime.date, datetime.time)):
                default_value = f"'{default_value.isoformat()}'"
            elif isinstance(default_value, bool):
                default_value = 1 if default_value else 0
                
            parts.append(f"DEFAULT {default_value}")
        
        if self._check:
            parts.append(self._check)
        
        if self._collation:
            parts.append(f"COLLATE {self._collation}")
        
        return " ".join(parts)
    
    def to_sql_value(self, value: Any) -> Any:
        """Преобразует значение в формат, совместимый с SQLite"""
        if value is None:
            return None
        
        # Сериализация
        serialized = self.serialize(value)
        
        # Дополнительная обработка для SQLite
        if isinstance(serialized, bool):
            return 1 if serialized else 0
        elif isinstance(serialized, (datetime.datetime, datetime.date, datetime.time)):
            return serialized.isoformat()
        
        return serialized
    
    def get_alter_sql(self, old_column: 'TableColumn') -> Optional[str]:
        """Генерирует SQL для изменения колонки (ALTER TABLE) для SQLite"""
        if self._name != old_column._name:
            # SQLite не поддерживает переименование колонок напрямую
            return None
        
        changes = []
        
        if self._type != old_column._type:
            changes.append(f"TYPE {self._type}")
        
        if self._nullable != old_column._nullable:
            changes.append("NOT NULL" if not self._nullable else "NULL")
        
        if self._default != old_column._default:
            if self._default is not None:
                # Форматирование значения по умолчанию
                default_value = self._default
                if isinstance(default_value, str) and default_value != "CURRENT_TIMESTAMP":
                    default_value = f"'{default_value}'"
                changes.append(f"DEFAULT {default_value}")
            else:
                changes.append("DROP DEFAULT")
        
        if changes:
            return f'ALTER TABLE ... ALTER COLUMN "{self._name}" {" ".join(changes)}'
        
        return None
    
    def default(self, value: Any) -> 'TableColumn':
        self._default = value
        return self
    
    def autoincrement(self, value: bool = True) -> 'TableColumn':
        self._autoincrement = value
        return self
    
    def check(self, condition: str) -> 'TableColumn':
        self._check = f'CHECK ({condition})'
        return self
    
    def nullable(self, value: bool = True) -> 'TableColumn':
        self._nullable = value
        return self
    
    def primary(self, value: bool = True) -> 'TableColumn':
        self._is_primary = value
        if value:
            self._nullable = False  # Первичный ключ не может быть nullable
        return self
    
    def unique(self, value: bool = True) -> 'TableColumn':
        self._is_unique = value
        return self
    
    def indexed(self, value: bool = True, index_name: str = None) -> 'TableColumn':
        """Помечает колонку для создания индекса"""
        self._indexed = value
        self._index_name: str = index_name if index_name is not None else f'idx_{self._name}'
        return self
    
    def collate(self, collation: str) -> 'TableColumn':
        """Устанавливает collation для колонки"""
        self._collation = collation
        return self
    
    def comment(self, text: str) -> 'TableColumn':
        """Добавляет комментарий к колонке"""
        self._comment = text
        return self
    
    def fk(self, reference: str) -> 'TableColumn':
        self._fk = reference
        return self
    
    def serialize(self, value: Any) -> Any:
        if value is None:
            return None
        try:
            if self._serializer:
                return self._serializer(value)
            
            # Стандартная обработка для различных типов
            if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
                return value.isoformat()
            elif isinstance(value, bool):
                return 1 if value else 0
            elif isinstance(value, (decimal.Decimal)):
                return str(value)
            elif isinstance(value, (list, dict, tuple, set)):
                return json.dumps(value, ensure_ascii=False)
            
            return value
        except Exception as e:
            raise ValueError(f"Ошибка сериализации значения {value} в колонке {self._name}: {e}")

    def deserialize(self, value: Any) -> Any:
        if value is None:
            return None
        try:
            if self._deserializer:
                return self._deserializer(value)
            return value
        except Exception as e:
            # Специфичные для SQLite сообщения об ошибках
            if self._type == 'INTEGER' and not isinstance(value, (int, str)):
                raise ValueError(f"Значение {value} не может быть преобразовано из INTEGER для колонке {self._name}")
            else:
                raise ValueError(f"Ошибка десериализации значения {value} в колонке {self._name}: {e}")
    
    def set_type(self, _type: str) -> 'TableColumn':
        self._type = _type
        return self
    
    def set_python_type(self, _type: type) -> 'TableColumn':
        self._python_type = _type
        return self
    
    def set_serializer(self, serializer: Callable) -> 'TableColumn':
        self._serializer = serializer
        return self
    
    def to_index_sql(self, table_name: str) -> str:
        if self._indexed:
            return f'CREATE INDEX IF NOT EXISTS {self._index_name} ON {table_name}({self._name})'
        return None
        
    @classmethod
    def _json_serializer(cls, data: Any) -> str:
        return json.dumps(data, ensure_ascii=False)

    def set_deserializer(self, deserializer: Callable) -> 'TableColumn':
        self._deserializer = deserializer
        return self
    
    def copy(self) -> 'TableColumn':
        """Создает копию колонки с теми же настройками"""
        new_col = TableColumn(self._name)
        new_col._python_type = self._python_type
        new_col._type = self._type
        new_col._default = self._default
        new_col._autoincrement = self._autoincrement
        new_col._check = self._check
        new_col._nullable = self._nullable
        new_col._is_primary = self._is_primary
        new_col._is_unique = self._is_unique
        new_col._indexed = self._indexed
        new_col._collation = self._collation
        new_col._comment = self._comment
        new_col._serializer = self._serializer
        new_col._deserializer = self._deserializer
        return new_col
    
    def get_properties(self) -> Dict[str, Any]:
        """Возвращает свойства колонки в виде словаря"""
        return {
            'name': self._name,
            'python_type': self._python_type,
            'type': self._type,
            'default': self._default,
            'autoincrement': self._autoincrement,
            'check': self._check,
            'nullable': self._nullable,
            'is_primary': self._is_primary,
            'is_unique': self._is_unique,
            'indexed': self._indexed,
            'collation': self._collation,
            'comment': self._comment
        }

    def is_primary_key(self) -> bool:
        return self._is_primary

    def is_nullable(self) -> bool:
        return self._nullable
    
    def is_indexed(self) -> bool:
        return self._indexed
    
    @property
    def name(self) -> str:
        return self._name
    
    @name.setter
    def name(self, value: str) -> None:
        self._name = value
    
    def sql_name(self) -> str:
        """Возвращает имя колонки в формате для SQL-запросов"""
        if self._name and " " in self._name:
            return f'"{self._name}"'
        return self._name
    
    # Методы для создания колонок разных типов
    @classmethod
    def INT(cls, name: str):
        return cls(name).set_python_type(int).set_type('INTEGER')
    
    @classmethod
    def TEXT(cls, name: str):
        return cls(name).set_python_type(str).set_type('TEXT')
    
    @classmethod
    def REAL(cls, name: str):
        return cls(name).set_python_type(float).set_type('REAL')
    
    @classmethod
    def NUMERIC(cls, name: str):
        return cls(name).set_python_type(float).set_type('NUMERIC')
    
    @classmethod
    def BOOL(cls, name: str):
        return cls(name).set_python_type(bool).set_type('INTEGER').set_serializer(lambda x: 1 if x else 0).set_deserializer(lambda x: bool(int(x)))
    
    @classmethod
    def BLOB(cls, name: str):
        return cls(name).set_python_type(bytes).set_type('BLOB')
    
    @classmethod
    def DATETIME(cls, name: str):
        return cls(name).set_python_type(datetime.datetime).set_type('TEXT').set_serializer(lambda x: x.isoformat()).set_deserializer(lambda x: datetime.datetime.fromisoformat(x))
    
    @classmethod
    def DATE(cls, name: str):
        return cls(name).set_python_type(datetime.date).set_type('TEXT').set_serializer(lambda x: x.isoformat()).set_deserializer(lambda x: datetime.date.fromisoformat(x))
    
    @classmethod
    def TIME(cls, name: str):
        return cls(name).set_python_type(datetime.time).set_type('TEXT').set_serializer(lambda x: x.isoformat()).set_deserializer(lambda x: datetime.time.fromisoformat(x))
    
    @classmethod
    def LIST(cls, name: str):
        return cls(name).set_python_type(list).set_type('TEXT').set_serializer(cls._json_serializer).set_deserializer(json.loads)
    
    @classmethod
    def TUPLE(cls, name: str):
        return cls(name).set_python_type(tuple).set_type('TEXT').set_serializer(cls._json_serializer).set_deserializer(lambda x: tuple(json.loads(x)))
    
    @classmethod
    def DICT(cls, name: str):
        return cls(name).set_python_type(dict).set_type('TEXT').set_serializer(cls._json_serializer).set_deserializer(json.loads)
    
    @classmethod
    def SET(cls, name: str):
        return cls(name).set_python_type(set).set_type('TEXT').set_serializer(lambda x: json.dumps(list(x), ensure_ascii=False)).set_deserializer(lambda x: set(json.loads(x)))
    
    @classmethod
    def DECIMAL(cls, name: str):
        return cls(name).set_python_type(decimal.Decimal).set_type('TEXT').set_serializer(str).set_deserializer(decimal.Decimal)
    
    @classmethod
    def FTS_VIRTUAL(cls, name: str):
        """Создает колонку для виртуальной таблицы полнотекстового поиска SQLite"""
        return cls(name).set_python_type(str).set_type('').set_serializer(None).set_deserializer(None)
    
    @classmethod
    def get(cls, name: str, _type: type) -> 'TableColumn':
        type_mapping = {
            str: cls.TEXT,
            int: cls.INT,
            float: cls.REAL,
            bool: cls.BOOL,
            bytes: cls.BLOB,
            datetime.datetime: cls.DATETIME,
            datetime.date: cls.DATE,
            datetime.time: cls.TIME,
            list: cls.LIST,
            tuple: cls.TUPLE,
            dict: cls.DICT,
            set: cls.SET
        }
        return type_mapping.get(_type, str)(name)
    
    def __repr__(self):
        return f'TableColumn[name={self._name}, type=({self._python_type}, {self._type}), primary_key={self._is_primary}, default={self._default}, nullable={self._nullable}, autoincrement={self._autoincrement}, check={self._check}, is_unique={self._is_unique}, is_indexed={self._indexed}, collation={self._collation}]'