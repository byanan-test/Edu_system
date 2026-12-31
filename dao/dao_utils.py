"""DAO 列表查询公共工具：统一处理关键词、筛选、排序和分页。"""


class PagedQueryMixin:
    """为各 DAO 提供分页列表查询能力。

    子类需提供：
    - SELECT_SQL：基础查询语句（含 FROM/JOIN）
    - KEYWORD_COLUMNS：参与关键词模糊匹配的 SQL 字段
    - FILTER_COLUMNS：{筛选参数名: (SQL 条件, 是否需要参数值)}
    - SORT_COLUMNS：{排序参数名: SQL 字段}
    - DEFAULT_SORT / DEFAULT_ORDER：默认排序字段与方向
    """

    SELECT_SQL = ""
    KEYWORD_COLUMNS = ()
    FILTER_COLUMNS = {}
    SORT_COLUMNS = {}
    DEFAULT_SORT = "id"
    DEFAULT_ORDER = "DESC"

    def query(self, keyword=None, filters=None, sort=None, order=None,
              page=1, page_size=10, extra_conditions=None):
        """按条件查询并返回 {items, total, page, page_size}。"""
        keyword = (keyword or "").strip()
        filters = filters or {}

        where_parts = []
        params = []

        if keyword and self.KEYWORD_COLUMNS:
            like_value = f"%{keyword}%"
            keyword_sql = " OR ".join(
                f"{column} LIKE %s" for column in self.KEYWORD_COLUMNS
            )
            where_parts.append(f"({keyword_sql})")
            params.extend([like_value] * len(self.KEYWORD_COLUMNS))

        for key, value in filters.items():
            spec = self.FILTER_COLUMNS.get(key)
            if spec is None or value is None or value == "":
                continue
            sql_expr, takes_param = spec
            where_parts.append(sql_expr)
            if takes_param:
                params.append(value)

        for condition, condition_params in extra_conditions or []:
            if condition:
                where_parts.append(condition)
                params.extend(condition_params or [])

        where_sql = (
            " WHERE " + " AND ".join(where_parts) if where_parts else ""
        )

        sort_sql = self.SORT_COLUMNS.get(sort, self.DEFAULT_SORT)
        direction = "ASC" if (order or self.DEFAULT_ORDER).lower() == "asc" else "DESC"
        order_sql = f" ORDER BY {sort_sql} {direction}"

        page = self._to_int(page, 1)
        if page < 1:
            page = 1
        page_size = self._to_int(page_size, 10)
        if page_size < 0:
            page_size = 10
        if page_size > 100:
            page_size = 100

        connection = self.db.connect_database()
        try:
            with connection.cursor() as cursor:
                count_sql = (
                    "SELECT COUNT(*) AS total FROM ("
                    f"{self.SELECT_SQL}{where_sql}"
                    ") AS count_table"
                )
                cursor.execute(count_sql, tuple(params))
                total = int(cursor.fetchone()["total"])

                if page_size > 0 and total > 0:
                    total_pages = (total + page_size - 1) // page_size
                    if page > total_pages:
                        page = total_pages

                list_sql = f"{self.SELECT_SQL}{where_sql}{order_sql}"
                list_params = list(params)
                if page_size > 0:
                    list_sql += " LIMIT %s OFFSET %s"
                    list_params.extend([page_size, (page - 1) * page_size])

                cursor.execute(list_sql, tuple(list_params))
                rows = cursor.fetchall()

            items = [self._row_to_object(row) for row in rows]
            return {
                "items": items,
                "total": total,
                "page": page,
                "page_size": page_size,
            }
        finally:
            connection.close()

    @staticmethod
    def _to_int(value, default):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default
