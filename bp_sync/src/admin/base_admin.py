from sqladmin import ModelView
from sqladmin.pagination import Pagination
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload
from starlette.requests import Request


# Базовые модели
class BaseAdmin(ModelView):  # type: ignore[misc]
    page_size = 50
    can_create = True
    can_edit = True
    can_delete = True
    can_export = True
    can_view_details = True
    icon = "fa-solid fa-table"

    async def list(self, request: Request) -> Pagination:
        """Возвращает список с исправленным подсчётом при поиске.

        В sqladmin 0.20.1 при поиске строится
        ``select(func.count()).select_from(stmt)``, где ``stmt`` — Select,
        что падает в SQLAlchemy 2.0. Оборачиваем его в subquery.
        """
        page = self.validate_page_number(request.query_params.get("page"), 1)
        page_size = self.validate_page_number(
            request.query_params.get("pageSize"), 0
        )
        page_size = min(
            page_size or self.page_size, max(self.page_size_options)
        )
        search = request.query_params.get("search", None)

        stmt = self.list_query(request)
        for relation in self._list_relations:
            stmt = stmt.options(selectinload(relation))

        stmt = self.sort_query(stmt, request)

        if search:
            stmt = self.search_query(stmt=stmt, term=search)
            count_stmt = select(func.count()).select_from(
                stmt.order_by(None).subquery()
            )
            count = await self.count(request, count_stmt)
        else:
            count = await self.count(request)

        stmt = stmt.limit(page_size).offset((page - 1) * page_size)
        rows = await self._run_query(stmt)

        return Pagination(
            rows=rows,
            page=page,
            page_size=page_size,
            count=count,
        )
