"""Catálogo fictício associado à ata de demonstração."""

from datetime import date

from models.tasks import Task

DEMO_TASKS = (
    Task("PORTAL-12", "Revisar formulário de matrícula", status="A fazer"),
    Task("PORTAL-18", "Publicar calendário de matrículas", "Bruno Costa", status="Em andamento"),
    Task("PORTAL-23", "Atualizar perguntas frequentes", "Camila Lima", date(2026, 12, 8), "A fazer"),
)
