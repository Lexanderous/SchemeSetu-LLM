from schemesetu.api.routes import account, admin, assistant, catalog, documents, tracker

ROUTERS = (account.router, catalog.router, assistant.router, documents.router, tracker.router, admin.router)
