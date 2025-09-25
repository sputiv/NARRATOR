from typing import Any

class Filter:
    OPERATOR_MAPPING = {
        '__gt': '>',
        '__lt': '<',
        '__ge': '>=',
        '__le': '<=',
        '__ne': '!=',
        '__in': 'IN',
        '__like': 'LIKE',
        '__between': 'BETWEEN',
        '__isnull': 'IS NULL',
        '__isnotnull': 'IS NOT NULL'
    }
    def __init__(self, **filters):
        self._filters: dict = filters
        self._columns: dict = self._get_columns_names()
    
    def _get_columns_names(self) -> dict[str, str]:
        column_names: dict = {}
        for k in self._filters.keys():
            column_name, condition = self._parse_field_conditions(k)
            column_names[k] = column_name
        return column_names
    
    def build_where_clause(self) -> tuple[str, tuple]:
        """Строит WHERE-часть запроса"""
        if not self._filters:
            return "", ()
        
        conditions = []
        values = []
        
        for field, value in self._filters.items():
            field_name, operator = self._parse_field_conditions(field)
            
            if operator == 'IN':
                if not isinstance(value, (list, tuple)):
                    raise ValueError("IN operator requires a list or tuple")
                placeholders = ', '.join(['?' for _ in value])
                conditions.append(f'{field_name} IN ({placeholders})')
                values.extend(value)
            elif operator == 'BETWEEN':
                if not isinstance(value, (list, tuple)) or len(value) != 2:
                    raise ValueError("BETWEEN operator requires a list/tuple with 2 values")
                conditions.append(f'{field_name} BETWEEN ? AND ?')
                values.extend(value)
            elif operator in ('IS NULL', 'IS NOT NULL'):
                conditions.append(f'{field_name} {operator}')
            else:
                conditions.append(f'{field_name} {operator} ?')
                values.append(value)
        
        return ' WHERE ' + ' AND '.join(conditions), tuple(values)
    
    def _parse_field_conditions(self, field: str) -> tuple[str, str]:
        """Парсит условия фильтрации"""
        for cond, operator in self.OPERATOR_MAPPING.items():
            if field.endswith(cond):
                return field.replace(cond, ''), operator
        return field, '='
    
    def keys(self):
        return self._columns.values()
    
    def values(self):
        return self._filters.values()
    
    def items(self):
        return [(self._columns.get(k), v) for k, v in self._filters.items()]