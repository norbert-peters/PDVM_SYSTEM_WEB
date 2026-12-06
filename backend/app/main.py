"""
PDVM System Web - FastAPI Application
Main entry point for the backend API
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.core.database import DatabasePool
from app.core.error_handlers import register_error_handlers
from app.api import auth, tables, admin, mandanten, menu, gcs, layout, views, dialogs, releases, workflow_drafts
from app.api import systemdaten, lookups, menu_editor, import_data, control_dict, frames, credentials, frame_actions, public_frames, icons, access, help as help_api

app = FastAPI(
    title="PDVM System API",
    description="Business Management System API",
    version="1.0.0"
)
register_error_handlers(app)

# Startup/Shutdown events
@app.on_event("startup")
async def startup():
    """Initialize database pools and run maintenance on startup"""
    await DatabasePool.create_pool()
    print("✅ Database pools initialized")
    
    # System-Datenbank-Wartung beim Start
    try:
        import asyncpg
        from app.core.connection_manager import ConnectionManager
        from app.core.mandant_db_maintenance import run_system_maintenance, run_auth_maintenance

        print("🔧 Starte Auth-Datenbank-Wartung...")
        auth_stats = await run_auth_maintenance(DatabasePool._pool_auth)
        print(
            f"✅ Auth-Wartung: link_uid={auth_stats['link_uid_synced']}, "
            f"ROOT={auth_stats['root_self_synced']}, "
            f"neue link_uid-Spalten={auth_stats['link_uid_columns_added']}"
        )

        from app.core.credential_service import refresh_credentials
        print(f"🔑 Gespeicherte Zugangsdaten geladen: {await refresh_credentials()}")
        
        print("🔧 Starte System-Datenbank-Wartung...")
        
        # Hole system_db URL
        system_config = await ConnectionManager.get_system_config("pdvm_system")
        system_db_url = system_config.to_url()
        
        # Erstelle temporären Pool für Wartung
        system_pool = await asyncpg.create_pool(system_db_url, min_size=1, max_size=2)
        
        try:
            maintenance_stats = await run_system_maintenance(system_pool)
            print(f"✅ System-Wartung: {len(maintenance_stats['tables_created'])} Tabellen erstellt, "
                  f"{len(maintenance_stats['tables_updated'])} aktualisiert, "
                f"{maintenance_stats['records_updated']} Datensätze korrigiert, "
                f"link_uid={maintenance_stats['link_uid_synced']}, "
                f"ROOT={maintenance_stats['root_self_synced']}")
        finally:
            await system_pool.close()
            
    except Exception as e:
        print(f"⚠️ System-Wartung fehlgeschlagen: {e}")
        # Nicht kritisch - Server läuft trotzdem

@app.on_event("shutdown")
async def shutdown():
    """Close database pools on shutdown"""
    from app.core.pool_registry import PoolRegistry
    from app.core.pdvm_datenbank import PdvmDatabase

    await PoolRegistry.close_all()
    PdvmDatabase.invalidate_template_cache()
    await DatabasePool.close_pool()
    print("✅ Database pools closed")

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:5174", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
app.include_router(mandanten.router, prefix="/api/mandanten", tags=["Mandanten"])
app.include_router(menu.router, prefix="/api/menu", tags=["Menu"])
app.include_router(systemdaten.router, prefix="/api/systemdaten", tags=["Systemdaten"])
app.include_router(lookups.router, prefix="/api/lookups", tags=["Lookups"])
app.include_router(menu_editor.router, prefix="/api/menu-editor", tags=["MenuEditor"])
app.include_router(gcs.router, prefix="/api/gcs", tags=["GCS"])
app.include_router(tables.router, prefix="/api/tables", tags=["Tables"])
app.include_router(admin.router, prefix="/api/admin", tags=["Administration"])
app.include_router(layout.router, prefix="/api/layout", tags=["Layout"])
app.include_router(views.router, prefix="/api/views", tags=["Views"])
app.include_router(dialogs.router, prefix="/api/dialogs", tags=["Dialogs"])
app.include_router(frames.router, prefix="/api/frames", tags=["Frames"])
app.include_router(public_frames.router, prefix="/api/public", tags=["Public"])
app.include_router(icons.router, prefix="/api/icons", tags=["Icons"])
app.include_router(access.router, prefix="/api/access", tags=["Access"])
app.include_router(help_api.router, prefix="/api/help", tags=["Help"])
app.include_router(credentials.router, prefix="/api/credentials", tags=["Credentials"])
app.include_router(frame_actions.router, prefix="/api/frame-actions", tags=["FrameActions"])
app.include_router(import_data.router, prefix="/api/import", tags=["ImportData"])
app.include_router(control_dict.router, prefix="/api/control", tags=["ControlDict"])
app.include_router(releases.router, prefix="/api/releases", tags=["Releases"])
app.include_router(workflow_drafts.router, prefix="/api/workflow-drafts", tags=["WorkflowDrafts"])

@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "PDVM System API",
        "version": "1.0.0",
        "docs": "/docs"
    }

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy"}
