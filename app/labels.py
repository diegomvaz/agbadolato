"""Rótulos em pt-BR dos enums do catálogo, usados pela API pública (/api/meta)."""

from app.models import CarStatus, EventType

CAR_STATUS_LABELS = {
    CarStatus.original: "Original",
    CarStatus.restored: "Restaurado",
    CarStatus.in_restoration: "Em restauração",
    CarStatus.restoration_queue: "Fila de restauração",
    CarStatus.awaiting_documents: "Aguardando documentação",
    CarStatus.stopped: "Parado",
    CarStatus.for_sale: "À venda",
    CarStatus.sold: "Vendido",
    CarStatus.unknown: "Desconhecido",
}

EVENT_TYPE_LABELS = {
    EventType.maintenance: "Manutenção",
    EventType.restoration: "Restauração",
    EventType.problem: "Problema",
    EventType.part_replacement: "Troca de peça",
    EventType.warehouse_move: "Mudança de local",
    EventType.documentation: "Documentação",
    EventType.acquisition: "Compra/chegada",
    EventType.sale: "Venda/saída",
    EventType.note: "Observação",
}
