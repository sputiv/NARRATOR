from typing import get_type_hints, ClassVar, Union, Dict, List, Optional, Any
from dataclasses import dataclass
from .TableColumn import TableColumn
from .DataManager import DataManager
from .BaseQuery import Filter

@dataclass
class ForeignKey:
    local_col: str
    ref_table: str
    ref_col: str
    on_delete: str = 'SET NULL'
    on_update: str = 'SET NULL'
    
    def __str__(self):
        return f'FOREIGN KEY ({self.local_col}) REFERENCES {self.ref_table}({self.ref_col})'


class TableModelMeta(type):
    """Метакласс для защиты атрибутов класса TableModel"""
    def __init__(cls, name, bases, namespace):
        """Вызывается при создании класса"""
        super().__init__(name, bases, namespace)
        # После создания класса помечаем, что инициализация завершена
        cls._class_initialized = True

    def __setattr__(cls, name, value):
        # Защищенные атрибуты класса
        protected_class_attrs = {'__tablename__', '__primary_key__', '__schema__', '__indices__'}
        
        # Разрешаем установку защищенных атрибутов только до инициализации класса
        if (name in protected_class_attrs and 
            getattr(cls, '_class_initialized', False) and
            hasattr(cls, name)):
            raise AttributeError(f"Атрибут класса '{name}' защищен от изменений")
        
        super().__setattr__(name, value)

class TableModel(metaclass=TableModelMeta):
    # Метаданные таблицы
    __tablename__: ClassVar[str]
    __primary_key__: ClassVar[Union[str, List[str]]]
    __foreign_keys__: ClassVar[List[ForeignKey]] = []
    __schema__: ClassVar[Dict[str, TableColumn]]
    __indices__: ClassVar[List[str]] = []
    
    def __init__(self, data_manager: DataManager = None):
        self._loaded: bool = False
        self._dirty: bool = False
        self._deleted: bool = False
        self._changed_columns: set[str] = set()
        self.data_manager: DataManager = data_manager or None
        
        for column_name, column_settings in self.__schema__.items():
            if column_settings._default is not None:
                if callable(column_settings._default):  # Исправлено здесь
                    setattr(self, column_name, column_settings._default())
                else:
                    setattr(self, column_name, column_settings._default)
            else:
                setattr(self, column_name, None)
    
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        # Временно отключаем защиту для инициализации схемы
        original_initialized = getattr(cls, '_class_initialized', False)
        cls._class_initialized = False
        
        # Строим схему и индексы
        cls.__schema__ = cls._build_schema()
        cls.__indices__ = cls._build_indices()
        cls._validate_foreign_key()
        
        cls._class_initialized = original_initialized
    
    def __setattr__(self, name, value):
        # Разрешаем изменение только служебных полей и полей схемы
        if (name.startswith('_') and 
            name not in ['_loaded', '_dirty', '_deleted', '_changed_columns'] and
            name not in self.__schema__):
            raise ValueError(f'{name} недоступно для изменения!')
        
        # Устанавливаем значение без валидации
        super().__setattr__(name, value)
        if name in self.__schema__:
            self.mark_dirty(name)
            self._changed_columns.add(name)

    def _validate_column(self, column_name, value):
        """Валидация и преобразование значения для конкретной колонки"""
        column = self.__schema__[column_name]
        
        # Преобразуем значение
        try:
            converted_value = column.convert_value(value)
        except ValueError as e:
            raise ValueError(f'Ошибка преобразования значения для колонки {column.name}: {e}')

        # Валидация ограничений
        if not column.validate_value(converted_value):
            raise ValueError(f'Значение {converted_value} не удовлетворяет ограничениям колонки {column.name}')
        
        return converted_value

    def validate(self):
        """Валидация всех полей объекта"""
        for column_name in self.__schema__.keys():
            value = getattr(self, column_name)
            try:
                validated_value = self._validate_column(column_name, value)
                if validated_value != value:
                    super().__setattr__(column_name, validated_value)
            except ValueError as e:
                raise ValueError(f"Ошибка валидации колонки {column_name}: {e}")

    @classmethod
    def _validate_foreign_key(cls) -> bool:
        fks: list[ForeignKey] = cls.__foreign_keys__
        if not fks:
            return True
        setted_schema: set = set(cls.__schema__.keys())
        for fk in fks:
            if fk.local_col not in setted_schema:
                raise ValueError(f"Некорректный внешний ключ. Колонка '{fk.local_col}' не является частью таблицы {cls.__class__.__name__}")
    
    @classmethod
    def _build_schema(cls) -> Dict[str, TableColumn]:
        """Построение схемы таблицы на основе аннотаций типов"""
        schema = {}
        type_hints = get_type_hints(cls)
        
        pk = cls.__primary_key__
        if isinstance(pk, str):
            pk = [pk]
        
        for field_name, field_type in type_hints.items():
            if field_name.startswith('_'):
                continue
            
            field_default_value = getattr(cls, field_name, None)
            
            if isinstance(field_default_value, TableColumn):
                # Создаем копию колонки для изоляции изменений
                column = field_default_value.copy()
                column.name = field_name
                schema[field_name] = column
                continue
            
            column = TableColumn.get(field_name, field_type)
            if column.validate_value(field_default_value):
                column = column.default(field_default_value)
            
            if field_name in pk:
                column = column.primary()
            
            column.validate()
            schema[field_name] = column

        return schema
    
    @classmethod
    def _build_indices(cls) -> List[str]:
        """Построение списка SQL-запросов для создания индексов"""
        indices = []
        for column_name, column in cls.__schema__.items():
            if column.is_indexed():
                index_sql = column.to_index_sql(cls.__tablename__)
                if index_sql:
                    indices.append(index_sql)
        return indices
    
    @classmethod
    def get_create_table_sql(cls) -> str:
        """Генерация SQL для создания таблицы с поддержкой внешних ключей"""
        columns_sql = []
        primary_keys = []
        foreign_keys = []
        
        # Проверяем, есть ли автоинкрементные колонки
        autoincrement_columns = []
        for column_name, column in cls.__schema__.items():
            if column._autoincrement:
                autoincrement_columns.append(column)
        
        # Если есть автоинкрементные колонки, проверяем корректность
        if autoincrement_columns:
            if len(autoincrement_columns) > 1:
                raise ValueError("Может быть только одна автоинкрементная колонка")
            
            autoinc_column = autoincrement_columns[0]
            if not autoinc_column._is_primary:
                raise ValueError("Автоинкрементная колонка должна быть первичным ключом")
            if autoinc_column._type != 'INTEGER':
                raise ValueError("Автоинкрементная колонка должна иметь тип INTEGER")
        
        for column_name, column in cls.__schema__.items():
            # Для автоинкрементной колонки добавляем специальное определение
            if column._autoincrement:
                column_def = f'"{column._name}" INTEGER PRIMARY KEY AUTOINCREMENT'
                
                # Добавляем остальные атрибуты колонки
                if not column._nullable:
                    column_def += " NOT NULL"
                if column._is_unique:
                    column_def += " UNIQUE"
                if column._check:
                    column_def += f" {column._check}"
                if column._collation:
                    column_def += f" COLLATE {column._collation}"
                    
                columns_sql.append(column_def)
            else:
                # Обычное определение колонки
                columns_sql.append(column.to_sql())
                
                # Собираем первичные ключи (кроме автоинкрементных)
                if column.is_primary_key() and not column._autoincrement:
                    primary_keys.append(column.sql_name())
        
        # Добавляем определение первичного ключа (только для не-автоинкрементных)
        if primary_keys:
            columns_sql.append(f"PRIMARY KEY ({', '.join(primary_keys)})")
        
        # Добавляем внешние ключи
        for fk in cls.__foreign_keys__:
            foreign_keys.append(str(fk))
        
        columns_sql.extend(foreign_keys)
        
        return f"CREATE TABLE IF NOT EXISTS {cls.__tablename__} (\n  {',\n  '.join(columns_sql)}\n)"
    
    @classmethod
    def get_create_indices_sql(cls) -> List[str]:
        """Генерация SQL для создания индексов"""
        return cls.__indices__
    
    def mark_dirty(self, column_name: str) -> None:
        """Помечает объект как измененный"""
        if self._loaded and not self._deleted:
            self._dirty = True
            self._changed_columns.add(column_name)
    
    def mark_deleted(self) -> None:
        """Помечает объект как удаленный"""
        self._deleted = True
        self._dirty = True
        self._changed_columns.clear()
    
    def to_dict(self) -> Dict[str, Any]:
        """Преобразует объект в словарь для сериализации"""
        result = {}
        for column_name in self.__schema__.keys():
            result[column_name] = getattr(self, column_name, None)
        return result
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'TableModel':
        """Создает объект из словаря"""
        instance = cls()
        for column_name, value in data.items():
            if column_name in cls.__schema__:
                setattr(instance, column_name, value)
        instance._loaded = True
        instance._dirty = False
        # Валидируем после загрузки
        instance.validate()
        return instance
    
    def get_insert_sql(self) -> tuple[str, tuple]:
        """Генерирует SQL и параметры для INSERT запроса"""
        # Валидируем перед генерацией SQL
        self.validate()
        
        columns = []
        placeholders = []
        values = []
        
        for column_name, column in self.__schema__.items():
            value = getattr(self, column_name, None)
            # Пропускаем автоинкрементные поля с None значением
            if value is None and column._autoincrement:
                continue
                
            columns.append(column.sql_name())
            placeholders.append('?')
            values.append(column.to_sql_value(value))
        
        sql = f"INSERT INTO {self.__tablename__} ({', '.join(columns)}) VALUES ({', '.join(placeholders)})"
        return sql, tuple(values)

    def get_update_sql(self) -> tuple[str, tuple]:
        """Генерирует SQL и параметры для UPDATE запроса"""
        if not self._loaded:
            raise ValueError("Нельзя сгенерировать UPDATE запрос для незагруженного объекта")
        
        # Валидируем перед генерацией SQL
        self.validate()
        
        set_clause = []
        values = []
        
        # Обновляем только измененные поля
        for column_name in self._changed_columns:
            column = self.__schema__[column_name]
            value = getattr(self, column_name)
            set_clause.append(f"{column.sql_name()} = ?")
            values.append(column.to_sql_value(value))
        
        # Добавляем условие WHERE по первичному ключу
        where_clause, where_values = self._get_primary_key_condition()
        values.extend(where_values)
        
        sql = f"UPDATE {self.__tablename__} SET {', '.join(set_clause)} {where_clause}"
        return sql, tuple(values)

    def get_delete_sql(self) -> tuple[str, tuple]:
        """Генерирует SQL и параметры для DELETE запроса"""
        if not self._loaded:
            raise ValueError("Нельзя сгенерировать DELETE запрос для незагруженного объекта")
        
        where_clause, values = self._get_primary_key_condition()
        sql = f"DELETE FROM {self.__tablename__} {where_clause}"
        return sql, tuple(values)

    def _get_primary_key_condition(self) -> tuple[str, list]:
        """Генерирует условие WHERE для первичного ключа"""
        pk_columns = self.get_primary_key_columns()
        conditions = []
        values = []
        
        for column in pk_columns:
            value = getattr(self, column.name)
            if value is None:
                raise ValueError(f"Первичный ключ {column.name} не может быть None")
            conditions.append(f"{column.sql_name()} = ?")
            values.append(column.to_sql_value(value))
        
        return f"WHERE {' AND '.join(conditions)}", values
    

    @classmethod
    def load(cls, data_manager: DataManager, **filters) -> Optional['TableModelFuture']:
        """Загружает один объект из базы данных по указанным фильтрам"""
        from .TableFuture import TableModelFuture
        
        if not filters:
            raise ValueError("Необходимо указать условия фильтрации")
        
        # Создаем объект фильтра и проверяем поля
        filter_obj = Filter(**filters)
        for base_field in set(filter_obj.keys()):
            if base_field not in cls.__schema__:
                raise ValueError(f"Колонка {base_field} не существует в таблице {cls.__tablename__}")
        
        # Строим WHERE-условие
        where_clause, values = filter_obj.build_where_clause()
        sql = f"SELECT * FROM {cls.__tablename__}{where_clause} LIMIT 1"
        
        # Используем Reader для выполнения запроса
        future = data_manager.reader.execute_query(sql, values, fetch_all=False)
        return TableModelFuture(future, cls, data_manager)

    def save(self) -> None:
        """Сохраняет объект в базу данных"""
        if not self.data_manager:
            raise ValueError("DataManager не установлен для этого экземпляра")
        
        print(f'{self.__class__}: {self.__dict__}')
        
        if not self._dirty and self._loaded:
            return
        try:
            # Валидируем перед сохранением
            self.validate()
            
            if self._deleted:
                # Если объект помечен на удаление, удаляем его
                sql, params = self.get_delete_sql()
                
                def delete_operation(conn):
                    cursor = conn.cursor()
                    cursor.execute(sql, params)
                    return cursor.rowcount
                
                self.data_manager.writer.enqueue(delete_operation)
                self._loaded = False
            elif self._loaded:
                # Обновление существующей записи
                sql, params = self.get_update_sql()
                
                def update_operation(conn):
                    cursor = conn.cursor()
                    cursor.execute(sql, params)
                    return cursor.rowcount
                
                self.data_manager.writer.enqueue(update_operation)
            else:
                # Вставка новой записи
                sql, params = self.get_insert_sql()
                
                def insert_operation(conn):
                    cursor = conn.cursor()
                    print(f'TEST: {sql} {params}')
                    cursor.execute(sql, params)
                    
                    # Если есть автоинкрементное поле, получаем его значение
                    pk_columns = self.get_primary_key_columns()
                    if len(pk_columns) == 1 and pk_columns[0]._autoincrement:
                        last_id = cursor.lastrowid
                        setattr(self, pk_columns[0].name, last_id)
                    
                    return cursor.rowcount
                
                self.data_manager.writer.enqueue(insert_operation)
                self._loaded = True
            
            self._dirty = False
            self._changed_columns.clear()
        except Exception as e:
            raise e
        
    def refresh(self) -> None:
        """Асинхронно обновляет объект из базы данных"""
        if not self.data_manager:
            raise ValueError("DataManager не установлен для этого экземпляра")
        
        if not self._loaded:
            raise ValueError("Нельзя обновить незагруженный объект")
        
        # Создаем условия для загрузки по первичному ключу
        pk_conditions = {}
        for pk_col in self.get_primary_key_columns():
            pk_conditions[pk_col.name] = getattr(self, pk_col.name)
        
        # Загружаем обновленные данные асинхронно
        future = self.load(self.data_manager, **pk_conditions)
        refreshed = future.result()  # Предполагается, что future имеет асинхронный result или используем loop
        
        if not refreshed:
            raise ValueError("Объект был удален из базы данных")
        
        # Обновляем атрибуты текущего объекта
        for attr_name in self.__schema__.keys():
            setattr(self, attr_name, getattr(refreshed, attr_name))
        
        self._dirty = False
        self._changed_columns.clear()

    def delete(self) -> None:
        """Удаляет объект из базы данных"""
        self.mark_deleted()
        self.save()
    
    @classmethod
    def load_all(cls, data_manager: DataManager, **filters) -> List['TableListFuture']:
        """Загружает все объекты, соответствующие фильтрам"""
        from .TableFuture import TableListFuture
        
        # Создаем объект фильтра и проверяем поля
        filter_obj = Filter(**filters) if filters else None
        if filter_obj:
            for base_field in set(filter_obj.keys()):
                if base_field not in cls.__schema__:
                    raise ValueError(f"Колонка {base_field} не существует в таблице {cls.__tablename__}")
        
        # Строим WHERE-условие
        where_clause, values = (filter_obj.build_where_clause() 
                               if filter_obj else ("", ()))
        sql = f"SELECT * FROM {cls.__tablename__}{where_clause}"
        
        # Используем Reader для выполнения запроса
        future = data_manager.reader.execute_query(sql, values, fetch_all=True)
        return TableListFuture(future, cls, data_manager)

    @classmethod
    def exists(cls, data_manager: DataManager, **filters) -> 'TableCountFuture':
        """Проверяет, существует ли объект с указанными параметрами, возвращает Future"""
        from .TableFuture import TableCountFuture
        
        if not filters:
            raise ValueError("Необходимо указать условия фильтрации")
        
        # Создаем объект фильтра и проверяем поля
        filter_obj = Filter(**filters)
        for base_field in set(filter_obj.keys()):
            if base_field not in cls.__schema__:
                raise ValueError(f"Колонка {base_field} не существует в таблице {cls.__tablename__}")
        
        # Строим WHERE-условие
        print('ОБЪЕКТ ФИЛЬТРА: ', filter_obj.__dict__)
        where_clause, values = filter_obj.build_where_clause()
        sql = f"SELECT COUNT(*) as count FROM {cls.__tablename__}{where_clause}"
        print(f'SQL В EXISTS: {sql} ', values)
        
        # Используем Reader для выполнения запроса
        future = data_manager.reader.execute_query(sql, values, fetch_all=False)
        return TableCountFuture(future, cls)

    def copy(self) -> 'TableModel':
        """Создает копию объекта"""
        copy_obj = self.__class__(self.data_manager)
        for column_name in self.__schema__.keys():
            setattr(copy_obj, column_name, getattr(self, column_name))
        
        copy_obj._loaded = self._loaded
        copy_obj._dirty = self._dirty
        copy_obj._deleted = self._deleted
        copy_obj._changed_columns = self._changed_columns.copy()
        
        return copy_obj
    
    @classmethod
    def get_primary_key_columns(cls) -> List[TableColumn]:
        """Возвращает список колонок, являющихся первичными ключами"""
        return [col for col_name, col in cls.__schema__.items() if col.is_primary_key()]
    
    @classmethod
    def get_column(cls, column_name: str) -> Optional[TableColumn]:
        """Возвращает колонку по имени"""
        return cls.__schema__.get(column_name)
    
    def __repr__(self):
        """Строковое представление объекта"""
        items = []
        for column_name in self.__schema__.keys():
            value = getattr(self, column_name, None)
            items.append(f"{column_name}={repr(value)}")
        
        return f"{self.__class__.__name__}({', '.join(items)})"
    
    def __hash__(self) -> int:
        if self._loaded:
            pk_columns = self.get_primary_key_columns()
            
            if len(pk_columns) > 1:
                pk_values = tuple(getattr(self, col.name) for col in pk_columns)
                return hash(pk_values)
            elif len(pk_columns) == 1:
                pk_value = getattr(self, pk_columns[0].name)
                if pk_value is not None:
                    return hash(pk_value)
        
        return id(self)
    
    def __eq__(self, other: object) -> bool:
        if not isinstance(other, self.__class__):
            return False
        
        # Если оба объекта загружены, сравниваем по первичному ключу
        if self._loaded and other._loaded:
            self_pk = tuple(getattr(self, col.name) for col in self.get_primary_key_columns())
            other_pk = tuple(getattr(other, col.name) for col in other.get_primary_key_columns())
            return self_pk == other_pk
        
        # Если оба объекта не загружены, сравниваем по id
        if not self._loaded and not other._loaded:
            return id(self) == id(other)
        
        # Если один загружен, а другой нет, они не могут быть равны
        return False
    
    def __getitem__(self, key: str) -> Any:
        if key in self.__schema__:
            return getattr(self, key)
        raise KeyError(f"Колонка '{key}' не найдена в схеме таблицы {self.__tablename__}")
    
    def __setitem__(self, key: str, value: Any) -> None:
        if key in self.__schema__:
            setattr(self, key, value)
        else:
            raise KeyError(f"Колонка '{key}' не найдена в схеме таблицы {self.__tablename__}")
    
    def __delitem__(self, key: str) -> None:
        if key not in self.__schema__:
            raise KeyError(f"Колонка '{key}' не найден в схеме таблицы {self.__tablename__}")
        
        column = self.__schema__[key]
        
        if not column.is_nullable() and column._default is None:
            raise ValueError(f'Невозможно удалить значение обязательной колонки {key} без значения по умолчанию')
        
        # Устанавливаем значение по умолчанию или None
        if column._default is not None:
            default_value = column._default() if callable(column._default) else column._default
            setattr(self, key, default_value)
        else:
            setattr(self, key, None)
    
    def __contains__(self, key: str) -> bool:
        """Проверяет, существует ли атрибут в схеме таблицы"""
        return key in self.__schema__
    
    def keys(self):
        """Возвращает имена всех атрибутов в схеме таблицы"""
        return self.__schema__.keys()
    
    def values(self):
        """Возвращает значения всех атрибутов"""
        return [getattr(self, key) for key in self.__schema__.keys()]
    
    def items(self):
        """Возвращает пары (имя, значение) для всех атрибутов"""
        return [(key, getattr(self, key)) for key in self.__schema__.keys()]