import { useMemo, useRef, useState } from "react"

import { useQuery, useQueryClient } from "@tanstack/react-query"

import {
  Check,
  Loader2,
  Network,
  Plus,
  Sparkles,
  Waypoints,
  X,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import {
  approveGraphRelation,
  createGraphConcept,
  createGraphRelation,
  deleteGraphRelation,
  getKnowledgeGraph,
  listGraphConcepts,
  suggestGraphRelations,
} from "@/lib/api"
import { cn } from "@/lib/utils"
import type {
  GraphEdge,
  GraphNodeType,
  GraphOrigin,
  GraphRelationType,
  GraphNode,
} from "@/types/api"

const ORIGIN_STYLES: Record<GraphOrigin, { label: string; dash: string; stroke: string; width: number }> = {
  structure: { label: "Estructura", dash: "", stroke: "#64748b", width: 1.2 },
  obsidian: { label: "Enlace de Obsidian", dash: "6 4", stroke: "#22d3ee", width: 1.6 },
  manual: { label: "Manual", dash: "", stroke: "#e2e8f0", width: 2 },
  ai: { label: "Sugerida por IA", dash: "3 3", stroke: "#c084fc", width: 1.6 },
}

const TYPE_STYLE: Record<GraphNodeType, { label: string; fill: string }> = {
  concept: { label: "Concepto", fill: "#a78bfa" },
  document: { label: "Documento", fill: "#60a5fa" },
  subject: { label: "Asignatura", fill: "#34d399" },
  topic: { label: "Tema", fill: "#fbbf24" },
  chapter: { label: "Capítulo", fill: "#94a3b8" },
}

const RELATION_LABELS: Record<GraphRelationType, string> = {
  belongs_to: "pertenece a",
  links_to: "enlaza con",
  mentions: "menciona",
  related: "relacionado con",
  prerequisite: "es previo a",
  co_occurs: "coocurre con",
}

interface Point {
  x: number
  y: number
}

const WIDTH = 800
const HEIGHT = 600

/** Layout de fuerzas propio (sin dependencias): repulsión + muelles + gravedad. */
function computeLayout(nodes: GraphNode[], edges: GraphEdge[]): Map<string, Point> {
  const positions = new Map<string, Point>()
  nodes.forEach((node, index) => {
    const angle = (index / Math.max(nodes.length, 1)) * 2 * Math.PI
    positions.set(node.id, {
      x: WIDTH / 2 + Math.cos(angle) * 230,
      y: HEIGHT / 2 + Math.sin(angle) * 170,
    })
  })
  const adjacency = edges
    .map((edge) => [`${edge.source_type}:${edge.source_id}`, `${edge.target_type}:${edge.target_id}`])
    .filter(([a, b]) => positions.has(a) && positions.has(b))
  for (let iteration = 0; iteration < 160; iteration += 1) {
    const forces = new Map<string, Point>()
    for (const node of nodes) {
      forces.set(node.id, { x: 0, y: 0 })
    }
    for (let i = 0; i < nodes.length; i += 1) {
      for (let j = i + 1; j < nodes.length; j += 1) {
        const a = positions.get(nodes[i].id)!
        const b = positions.get(nodes[j].id)!
        let dx = a.x - b.x
        let dy = a.y - b.y
        let distance = Math.hypot(dx, dy) || 1
        if (distance > 380) continue
        const strength = Math.min(2200 / (distance * distance), 3.2)
        dx /= distance
        dy /= distance
        const fa = forces.get(nodes[i].id)!
        const fb = forces.get(nodes[j].id)!
        forces.set(nodes[i].id, { x: fa.x + dx * strength, y: fa.y + dy * strength })
        forces.set(nodes[j].id, { x: fb.x - dx * strength, y: fb.y - dy * strength })
      }
    }
    for (const [a, b] of adjacency) {
      const pa = positions.get(a)!
      const pb = positions.get(b)!
      const dx = pb.x - pa.x
      const dy = pb.y - pa.y
      const distance = Math.hypot(dx, dy) || 1
      const pull = (distance - 95) * 0.02
      const nx = (dx / distance) * pull
      const ny = (dy / distance) * pull
      const fa = forces.get(a)!
      const fb = forces.get(b)!
      forces.set(a, { x: fa.x + nx, y: fa.y + ny })
      forces.set(b, { x: fb.x - nx, y: fb.y - ny })
    }
    for (const node of nodes) {
      const position = positions.get(node.id)!
      const force = forces.get(node.id)!
      const cx = (WIDTH / 2 - position.x) * 0.015
      const cy = (HEIGHT / 2 - position.y) * 0.015
      positions.set(node.id, {
        x: Math.max(46, Math.min(WIDTH - 46, position.x + force.x + cx)),
        y: Math.max(40, Math.min(HEIGHT - 40, position.y + force.y + cy)),
      })
    }
  }
  return positions
}

function nodeKey(type: GraphNodeType, id: string): string {
  return `${type}:${id}`
}

/**
 * Mapa de conocimientos (Fase 8, §14): grafo real con origen por relación —
 * estructura, enlaces de Obsidian, manuales y sugerencias IA (pendientes hasta
 * que el usuario las aprueba; evidencia de co-ocurrencia, nunca solo
 * similitud vectorial).
 */
export function KnowledgeGraphPage() {
  const queryClient = useQueryClient()
  const [includePending, setIncludePending] = useState(true)
  const [originFilter, setOriginFilter] = useState<string>("")
  const graph = useQuery({
    queryKey: ["knowledge-graph", includePending, originFilter],
    queryFn: () => getKnowledgeGraph({ include_pending: includePending, origins: originFilter || undefined }),
  })
  const concepts = useQuery({ queryKey: ["graph-concepts"], queryFn: () => listGraphConcepts() })

  const [selected, setSelected] = useState<GraphNode | GraphEdge | null>(null)
  const [selectedKind, setSelectedKind] = useState<"node" | "edge" | null>(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [conceptName, setConceptName] = useState("")
  const [conceptSummary, setConceptSummary] = useState("")
  const [relationTarget, setRelationTarget] = useState("")
  const [relationType, setRelationType] = useState<GraphRelationType>("related")

  const nodes = graph.data?.nodes ?? []
  const edges = graph.data?.edges ?? []
  const positions = useMemo(() => computeLayout(nodes, edges), [graph.data])
  const degrees = useMemo(() => {
    const map = new Map<string, number>()
    for (const edge of edges) {
      map.set(nodeKey(edge.source_type, edge.source_id), (map.get(nodeKey(edge.source_type, edge.source_id)) ?? 0) + 1)
      map.set(nodeKey(edge.target_type, edge.target_id), (map.get(nodeKey(edge.target_type, edge.target_id)) ?? 0) + 1)
    }
    return map
  }, [edges])

  const svgRef = useRef<SVGSVGElement | null>(null)
  const [view, setView] = useState({ x: 0, y: 0, w: WIDTH, h: HEIGHT })
  const dragRef = useRef<{ x: number; y: number } | null>(null)

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["knowledge-graph"] })
    await queryClient.invalidateQueries({ queryKey: ["graph-concepts"] })
  }

  const run = async (action: () => Promise<string>) => {
    setBusy(true)
    setError(null)
    setMessage(null)
    try {
      setMessage(await action())
    } catch (panelError) {
      setError(panelError instanceof Error ? panelError.message : "La operación falló.")
    } finally {
      setBusy(false)
    }
  }

  const onWheel = (event: React.WheelEvent) => {
    event.preventDefault()
    const factor = event.deltaY > 0 ? 1.12 : 0.89
    setView((previous) => {
      const width = Math.max(240, Math.min(WIDTH * 3, previous.w * factor))
      const height = width * (HEIGHT / WIDTH)
      return { x: previous.x + (previous.w - width) / 2, y: previous.y + (previous.h - height) / 2, w: width, h: height }
    })
  }

  const conceptList = concepts.data ?? []
  const selectedNode = selectedKind === "node" ? (selected as GraphNode) : null
  const selectedEdge = selectedKind === "edge" ? (selected as GraphEdge) : null
  const nodeEdges = (node: GraphNode) =>
    edges.filter(
      (edge) =>
        nodeKey(edge.source_type, edge.source_id) === node.id ||
        nodeKey(edge.target_type, edge.target_id) === node.id
    )

  return (
    <div className="space-y-6 animate-fade-in">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Mapa de conocimientos</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Relaciones entre tus conocimientos con su origen declarado: estructura real, enlaces de
          Obsidian, manuales y sugerencias de IA (pendientes hasta que las apruebes; se apoyan en
          co-ocurrencia en fragmentos reales, nunca solo en similitud vectorial).
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {(Object.keys(ORIGIN_STYLES) as GraphOrigin[]).map((origin) => (
          <button
            key={origin}
            type="button"
            onClick={() => setOriginFilter(originFilter === origin ? "" : origin)}
            className={cn(
              "flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs",
              originFilter === origin || originFilter === ""
                ? "border-primary bg-primary/10 text-primary"
                : "text-muted-foreground hover:bg-accent/40"
            )}
          >
            <svg width="18" height="6" aria-hidden>
              <line x1="0" y1="3" x2="18" y2="3" stroke={ORIGIN_STYLES[origin].stroke} strokeWidth="2" strokeDasharray={ORIGIN_STYLES[origin].dash || undefined} />
            </svg>
            {ORIGIN_STYLES[origin].label}
            {graph.data?.counts_by_origin[origin] ? ` (${graph.data.counts_by_origin[origin]})` : ""}
          </button>
        ))}
        <button
          type="button"
          onClick={() => setIncludePending((value) => !value)}
          className={cn(
            "rounded-full border px-3 py-1 text-xs",
            includePending ? "border-primary bg-primary/10 text-primary" : "text-muted-foreground hover:bg-accent/40"
          )}
        >
          Mostrar pendientes de IA
        </button>
      </div>

      <div className="flex flex-col gap-4 lg:flex-row">
        <Card className="flex-1">
          <CardContent className="relative p-2">
            {graph.isLoading ? (
              <div className="flex h-[60vh] items-center justify-center text-muted-foreground">
                <Loader2 className="h-5 w-5 animate-spin" /> Cargando grafo…
              </div>
            ) : nodes.length === 0 ? (
              <div className="flex h-[60vh] flex-col items-center justify-center gap-2 text-center text-muted-foreground">
                <Network className="h-8 w-8 opacity-40" />
                <p className="text-sm">
                  Aún no hay relaciones que mostrar. Crea conceptos, sincroniza tu bóveda de
                  Obsidian o genera sugerencias desde un concepto.
                </p>
              </div>
            ) : (
              <svg
                ref={svgRef}
                viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`}
                className="h-[60vh] w-full cursor-grab touch-none rounded-md border bg-background/60"
                onWheel={onWheel}
                onPointerDown={(event) => {
                  dragRef.current = { x: event.clientX, y: event.clientY }
                }}
                onPointerMove={(event) => {
                  if (!dragRef.current) return
                  const svg = svgRef.current
                  if (!svg) return
                  const scale = view.w / svg.clientWidth
                  setView((previous) => ({
                    ...previous,
                    x: previous.x - (event.clientX - dragRef.current!.x) * scale,
                    y: previous.y - (event.clientY - dragRef.current!.y) * scale,
                  }))
                  dragRef.current = { x: event.clientX, y: event.clientY }
                }}
                onPointerUp={() => {
                  dragRef.current = null
                }}
                onPointerLeave={() => {
                  dragRef.current = null
                }}
                role="img"
                aria-label="Grafo de conocimientos"
              >
                {edges.map((edge) => {
                  const a = positions.get(nodeKey(edge.source_type, edge.source_id))
                  const b = positions.get(nodeKey(edge.target_type, edge.target_id))
                  if (!a || !b) return null
                  const style = ORIGIN_STYLES[edge.origin]
                  const isPending = edge.origin === "ai" && edge.status === "pending"
                  const stroke = isPending ? "#fb923c" : style.stroke
                  return (
                    <g key={edge.id} onClick={(event) => { event.stopPropagation(); setSelected(edge); setSelectedKind("edge") }}>
                      <line
                        x1={a.x} y1={a.y} x2={b.x} y2={b.y}
                        stroke={stroke}
                        strokeWidth={style.width + (isPending ? 0.4 : 0)}
                        strokeDasharray={style.dash || undefined}
                        opacity={0.85}
                        className="cursor-pointer"
                      />
                      <circle cx={(a.x + b.x) / 2} cy={(a.y + b.y) / 2} r="14" fill="transparent" className="cursor-pointer" />
                      {isPending && (
                        <text x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 - 4} textAnchor="middle" fontSize="8" fill="#fb923c">
                          pendiente
                        </text>
                      )}
                    </g>
                  )
                })}
                {nodes.map((node) => {
                  const point = positions.get(node.id)
                  if (!point) return null
                  const radius = 8 + Math.min((degrees.get(node.id) ?? 0) * 2.2, 14)
                  const isSelected = selectedNode?.id === node.id
                  return (
                    <g
                      key={node.id}
                      onClick={(event) => { event.stopPropagation(); setSelected(node); setSelectedKind("node") }}
                      className="cursor-pointer"
                    >
                      <circle
                        cx={point.x} cy={point.y} r={radius + 3}
                        fill={isSelected ? TYPE_STYLE[node.type].fill : "transparent"}
                        opacity={isSelected ? 0.25 : 0}
                      />
                      <circle
                        cx={point.x} cy={point.y} r={radius}
                        fill={TYPE_STYLE[node.type].fill}
                        stroke={isSelected ? "#fff" : "transparent"}
                        strokeWidth={1.5}
                      />
                      <text
                        x={point.x} y={point.y + radius + 11}
                        textAnchor="middle" fontSize="10" fill="currentColor"
                        className="select-none fill-foreground/90"
                      >
                        {node.label.length > 24 ? `${node.label.slice(0, 22)}…` : node.label}
                      </text>
                      <circle cx={point.x} cy={point.y} r={radius + 6} fill="transparent" />
                    </g>
                  )
                })}
              </svg>
            )}
            <div className="mt-2 flex flex-wrap gap-2 text-[10px] text-muted-foreground">
              {(Object.keys(TYPE_STYLE) as GraphNodeType[]).map((type) => (
                <span key={type} className="flex items-center gap-1">
                  <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: TYPE_STYLE[type].fill }} />
                  {TYPE_STYLE[type].label}
                </span>
              ))}
              <span>· rueda para zoom, arrastra para mover</span>
            </div>
          </CardContent>
        </Card>

        <div className="w-full space-y-4 lg:w-80">
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base">
                <Waypoints className="h-4 w-4" aria-hidden /> Detalle
              </CardTitle>
              <CardDescription>Selecciona un nodo o una relación en el grafo.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {message && <p className="text-xs text-primary">{message}</p>}
              {error && <p className="text-xs text-destructive">{error}</p>}
              {selectedNode && (
                <div className="space-y-3">
                  <div className="flex items-center gap-2">
                    <span className="inline-block h-3 w-3 rounded-full" style={{ background: TYPE_STYLE[selectedNode.type].fill }} />
                    <span className="font-semibold">{selectedNode.label}</span>
                    <Badge variant="secondary">{TYPE_STYLE[selectedNode.type].label}</Badge>
                  </div>
                  {nodeEdges(selectedNode).length === 0 && (
                    <p className="text-xs text-muted-foreground">Sin relaciones todavía.</p>
                  )}
                  <div className="space-y-1.5">
                    {nodeEdges(selectedNode).map((edge) => {
                      const otherId = nodeKey(edge.source_type, edge.source_id) === selectedNode.id
                        ? nodeKey(edge.target_type, edge.target_id)
                        : nodeKey(edge.source_type, edge.source_id)
                      const other = nodes.find((n) => n.id === otherId)
                      return (
                        <div key={edge.id} className="rounded-md border px-2 py-1.5 text-xs">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span style={{ color: edge.origin === "ai" && edge.status === "pending" ? "#fb923c" : ORIGIN_STYLES[edge.origin].stroke }}>
                              {ORIGIN_STYLES[edge.origin].label}
                            </span>
                            · {RELATION_LABELS[edge.relation_type]} <strong>{other?.label ?? otherId}</strong>
                            {edge.evidence.length > 0 && <Badge variant="muted">{edge.evidence.length} evidencias</Badge>}
                          </div>
                          {edge.explanation && <p className="mt-1 text-muted-foreground">{edge.explanation}</p>}
                          {edge.origin === "ai" && edge.status === "pending" && (
                            <div className="mt-1.5 flex gap-1.5">
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={busy}
                                onClick={() =>
                                  void run(async () => {
                                    await approveGraphRelation(edge.relation_id ?? edge.id)
                                    await refresh()
                                    return "Relación aprobada: ahora es parte del mapa."
                                  })
                                }
                              >
                                <Check className="h-3.5 w-3.5" /> Aprobar
                              </Button>
                              <Button
                                size="sm"
                                variant="ghost"
                                disabled={busy}
                                onClick={() =>
                                  void run(async () => {
                                    await deleteGraphRelation(edge.relation_id ?? edge.id)
                                    await refresh()
                                    return "Sugerencia rechazada y eliminada."
                                  })
                                }
                              >
                                <X className="h-3.5 w-3.5" /> Rechazar
                              </Button>
                            </div>
                          )}
                        </div>
                      )
                    })}
                  </div>
                  {selectedNode.type === "concept" && (
                    <Button
                      size="sm"
                      variant="outline"
                      className="w-full"
                      disabled={busy}
                      onClick={() =>
                        void run(async () => {
                          const conceptId = String(selectedNode.ref.id ?? selectedNode.id.replace("concept:", ""))
                          const created = await suggestGraphRelations(conceptId)
                          await queryClient.invalidateQueries({ queryKey: ["knowledge-graph"] })
                          return created.length
                            ? `${created.length} sugerencia(s) creada(s) con evidencia real; revísalas y apruébalas.`
                            : "No hay candidatas con co-ocurrencia real: nada sugerido (no se inventa)."
                        })
                      }
                    >
                      {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                      Sugerir relaciones con IA
                    </Button>
                  )}
                  {selectedNode.type === "concept" && conceptList.length > 1 && (
                    <div className="space-y-1.5 border-t pt-2">
                      <p className="text-xs font-semibold">Relación manual</p>
                      <select
                        value={relationTarget}
                        onChange={(event) => setRelationTarget(event.target.value)}
                        className="w-full rounded-md border bg-card px-2 py-1.5 text-xs"
                        aria-label="Concepto destino"
                      >
                        <option value="">Relacionar con…</option>
                        {conceptList
                          .filter((concept) => `concept:${concept.id}` !== selectedNode.id)
                          .map((concept) => (
                            <option key={concept.id} value={concept.id}>{concept.name}</option>
                          ))}
                      </select>
                      <select
                        value={relationType}
                        onChange={(event) => setRelationType(event.target.value as GraphRelationType)}
                        className="w-full rounded-md border bg-card px-2 py-1.5 text-xs"
                        aria-label="Tipo de relación"
                      >
                        <option value="related">relacionado con</option>
                        <option value="prerequisite">es previo a</option>
                      </select>
                      <Button
                        size="sm"
                        variant="outline"
                        className="w-full"
                        disabled={busy || !relationTarget}
                        onClick={() =>
                          void run(async () => {
                            const conceptId = String(selectedNode.ref.id ?? selectedNode.id.replace("concept:", ""))
                            await createGraphRelation({
                              source_type: "concept",
                              source_id: conceptId,
                              target_type: "concept",
                              target_id: relationTarget,
                              relation_type: relationType,
                            })
                            await refresh()
                            return "Relación manual creada (aprobada por definición)."
                          })
                        }
                      >
                        <Plus className="h-3.5 w-3.5" /> Crear relación manual
                      </Button>
                    </div>
                  )}
                </div>
              )}
              {selectedEdge && (
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant={selectedEdge.origin === "ai" && selectedEdge.status === "pending" ? "destructive" : "secondary"}>
                      {ORIGIN_STYLES[selectedEdge.origin].label}
                      {selectedEdge.origin === "ai" && selectedEdge.status === "pending" ? " (pendiente)" : ""}
                    </Badge>
                    <Badge variant="muted">{RELATION_LABELS[selectedEdge.relation_type]}</Badge>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    {nodes.find((n) => n.id === nodeKey(selectedEdge.source_type, selectedEdge.source_id))?.label} →{" "}
                    {nodes.find((n) => n.id === nodeKey(selectedEdge.target_type, selectedEdge.target_id))?.label}
                  </p>
                  {selectedEdge.explanation && <p className="text-xs">{selectedEdge.explanation}</p>}
                  {selectedEdge.evidence.length > 0 && (
                    <p className="text-xs text-muted-foreground">
                      Evidencia real: {selectedEdge.evidence.length} fragmento(s)
                      {selectedEdge.evidence.some((item) => (item as { pages?: number[] }).pages?.length)
                        ? ` (páginas ${[...new Set(selectedEdge.evidence.flatMap((item) => (item as { pages?: number[] }).pages ?? []))].sort((a, b) => a - b).join(", ")})`
                        : ""}
                      .
                    </p>
                  )}
                  {selectedEdge.origin === "ai" && selectedEdge.status === "pending" && (
                    <div className="flex gap-1.5">
                      <Button size="sm" variant="outline" disabled={busy}
                        onClick={() => void run(async () => { await approveGraphRelation(selectedEdge.relation_id ?? selectedEdge.id); await refresh(); return "Relación aprobada." })}>
                        <Check className="h-3.5 w-3.5" /> Aprobar
                      </Button>
                      <Button size="sm" variant="ghost" disabled={busy}
                        onClick={() => void run(async () => { await deleteGraphRelation(selectedEdge.relation_id ?? selectedEdge.id); await refresh(); return "Sugerencia rechazada." })}>
                        <X className="h-3.5 w-3.5" /> Rechazar
                      </Button>
                    </div>
                  )}
                </div>
              )}
              {!selected && <p className="text-xs text-muted-foreground">Nada seleccionado todavía.</p>}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-base">Nuevo concepto</CardTitle>
              <CardDescription>Los conceptos son los nodos explícitos de tu mapa.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2">
              {!creating ? (
                <Button size="sm" variant="outline" className="w-full" onClick={() => setCreating(true)}>
                  <Plus className="h-3.5 w-3.5" /> Añadir concepto
                </Button>
              ) : (
                <>
                  <input
                    value={conceptName}
                    onChange={(event) => setConceptName(event.target.value)}
                    placeholder="Nombre del concepto"
                    className="w-full rounded-md border bg-card px-2.5 py-1.5 text-sm"
                    aria-label="Nombre del concepto"
                  />
                  <textarea
                    value={conceptSummary}
                    onChange={(event) => setConceptSummary(event.target.value)}
                    placeholder="Resumen (opcional)"
                    rows={2}
                    className="w-full resize-none rounded-md border bg-card px-2.5 py-1.5 text-sm"
                    aria-label="Resumen del concepto"
                  />
                  <div className="flex gap-1.5">
                    <Button
                      size="sm"
                      className="flex-1"
                      disabled={busy || !conceptName.trim()}
                      onClick={() =>
                        void run(async () => {
                          await createGraphConcept({ name: conceptName.trim(), summary: conceptSummary.trim() || undefined })
                          setConceptName("")
                          setConceptSummary("")
                          setCreating(false)
                          await refresh()
                          return "Concepto creado; selecciónalo en el grafo para relacionarlo."
                        })
                      }
                    >
                      Crear
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setCreating(false)}>Cancelar</Button>
                  </div>
                </>
              )}
              {conceptList.length > 0 && (
                <div className="border-t pt-2">
                  <p className="text-xs font-semibold">Conceptos ({conceptList.length})</p>
                  <div className="mt-1 flex flex-wrap gap-1">
                    {conceptList.map((concept) => (
                      <Badge key={concept.id} variant="muted">{concept.name}</Badge>
                    ))}
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          {graph.data && Object.keys(graph.data.counts_by_origin).length > 0 && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-2 text-base">
                  <Network className="h-4 w-4" aria-hidden /> Origen de las relaciones
                </CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="space-y-1 text-sm">
                  {(Object.keys(ORIGIN_STYLES) as GraphOrigin[]).map((origin) =>
                    graph.data?.counts_by_origin[origin] ? (
                      <li key={origin} className="flex items-center justify-between">
                        <span className="flex items-center gap-2">
                          <svg width="20" height="6" aria-hidden>
                            <line x1="0" y1="3" x2="20" y2="3" stroke={ORIGIN_STYLES[origin].stroke} strokeWidth="2" strokeDasharray={ORIGIN_STYLES[origin].dash || undefined} />
                          </svg>
                          {ORIGIN_STYLES[origin].label}
                        </span>
                        <span className="text-muted-foreground">{graph.data.counts_by_origin[origin]}</span>
                      </li>
                    ) : null
                  )}
                </ul>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
      {busy && (
        <div className="pointer-events-none fixed bottom-4 right-4 flex items-center gap-2 rounded-md border bg-card px-3 py-2 text-xs">
          <Loader2 className="h-3.5 w-3.5 animate-spin" /> Trabajando…
        </div>
      )}
    </div>
  )
}
