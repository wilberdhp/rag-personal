import type { ReactNode } from "react"

/**
 * Renderizador Markdown mínimo y seguro para las respuestas del chat (§15).
 *
 * Construye elementos React directamente (sin dangerouslySetInnerHTML), por lo
 * que todo el texto queda escapado por React. Soporta: encabezados, listas,
 * bloques de código cercados, tablas simples, negrita/cursiva/código en línea,
 * enlaces [texto](url) y fórmulas $...$ (mostradas monoespaciadas; el render
 * matemático completo llega con las herramientas de estudio).
 */

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  // divide por **negrita**, *cursiva*, `código`, $fórmula$ y [enlace](url)
  const pattern =
    /(\*\*[^*]+\*\*)|(\*[^*\n]+\*)|(`[^`\n]+`)|(\$[^$\n]+\$)|(\[[^\]]+\]\([^)\s]+\))/
  const nodes: ReactNode[] = []
  let rest = text
  let index = 0
  while (rest) {
    const match = pattern.exec(rest)
    if (!match || match.index === undefined) {
      nodes.push(rest)
      break
    }
    if (match.index > 0) nodes.push(rest.slice(0, match.index))
    const token = match[0]
    const key = `${keyPrefix}-${index++}`
    if (token.startsWith("**")) {
      nodes.push(<strong key={key}>{token.slice(2, -2)}</strong>)
    } else if (token.startsWith("*")) {
      nodes.push(<em key={key}>{token.slice(1, -1)}</em>)
    } else if (token.startsWith("`")) {
      nodes.push(
        <code key={key} className="rounded bg-muted px-1 py-0.5 font-mono text-[0.85em]">
          {token.slice(1, -1)}
        </code>
      )
    } else if (token.startsWith("$")) {
      nodes.push(
        <code key={key} className="rounded bg-muted px-1 py-0.5 font-mono text-[0.85em] italic">
          {token.slice(1, -1)}
        </code>
      )
    } else {
      const linkMatch = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(token)
      if (linkMatch) {
        nodes.push(
          <a key={key} href={linkMatch[2]} target="_blank" rel="noreferrer" className="underline underline-offset-2">
            {linkMatch[1]}
          </a>
        )
      } else {
        nodes.push(token)
      }
    }
    rest = rest.slice(match.index + token.length)
  }
  return nodes
}

function renderTable(lines: string[], key: string): ReactNode {
  const rows = lines
    .map((line) => line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim()))
    .filter((cells) => !cells.every((cell) => /^:?-{2,}:?$/.test(cell)))
  if (rows.length === 0) return null
  const [header, ...body] = rows
  return (
    <div key={key} className="my-2 overflow-x-auto">
      <table className="w-full min-w-[320px] border text-sm">
        <thead>
          <tr className="bg-muted/50 text-left">
            {header.map((cell, i) => (
              <th key={i} className="border px-2 py-1 font-medium">{renderInline(cell, `${key}-h${i}`)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {body.map((cells, rowIndex) => (
            <tr key={rowIndex}>
              {cells.map((cell, i) => (
                <td key={i} className="border px-2 py-1">{renderInline(cell, `${key}-r${rowIndex}c${i}`)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = []
  const lines = text.split("\n")
  let index = 0
  while (index < lines.length) {
    const line = lines[index]

    // bloque de código cercado ``` ... ```
    if (line.trimStart().startsWith("```")) {
      const language = line.trim().slice(3).trim()
      const buffer: string[] = []
      index += 1
      while (index < lines.length && !lines[index].trimStart().startsWith("```")) {
        buffer.push(lines[index])
        index += 1
      }
      index += 1 // cierre
      blocks.push(
        <pre key={`code-${blocks.length}`} className="my-2 overflow-x-auto rounded-md border bg-muted/40 p-2.5">
          <code className="font-mono text-xs leading-relaxed" data-language={language || undefined}>
            {buffer.join("\n")}
          </code>
        </pre>
      )
      continue
    }

    // tabla markdown
    if (line.trim().startsWith("|") && index + 1 < lines.length && /^\s*\|[\s:|-]+\|\s*$/.test(lines[index + 1])) {
      const tableLines: string[] = []
      while (index < lines.length && lines[index].trim().startsWith("|")) {
        tableLines.push(lines[index])
        index += 1
      }
      blocks.push(renderTable(tableLines, `table-${blocks.length}`) ?? tableLines.join("\n"))
      continue
    }

    // encabezados
    const heading = /^(#{1,4})\s+(.*)$/.exec(line)
    if (heading) {
      const level = heading[1].length
      const className =
        level === 1
          ? "mt-3 mb-1 text-base font-semibold"
          : level === 2
            ? "mt-3 mb-1 text-sm font-semibold"
            : "mt-2 mb-1 text-sm font-medium"
      blocks.push(
        <p key={`h-${blocks.length}`} className={className}>
          {renderInline(heading[2], `h-${blocks.length}`)}
        </p>
      )
      index += 1
      continue
    }

    // listas
    const bullet = /^\s*[-*]\s+/
    const ordered = /^\s*\d+[.)]\s+/
    if (bullet.test(line) || ordered.test(line)) {
      const isOrdered = ordered.test(line)
      const items: string[] = []
      const pattern = isOrdered ? ordered : bullet
      while (index < lines.length && pattern.test(lines[index])) {
        items.push(lines[index].replace(pattern, ""))
        index += 1
      }
      const ListTag = isOrdered ? "ol" : "ul"
      blocks.push(
        <ListTag
          key={`l-${blocks.length}`}
          className={cnList(isOrdered)}
        >
          {items.map((item, i) => (
            <li key={i} className="ml-4 list-outside">{renderInline(item, `l-${blocks.length}-${i}`)}</li>
          ))}
        </ListTag>
      )
      continue
    }

    // línea en blanco → separador de párrafo
    if (!line.trim()) {
      index += 1
      continue
    }

    // párrafo (agrupa líneas contiguas)
    const paragraph: string[] = []
    while (
      index < lines.length &&
      lines[index].trim() &&
      !lines[index].trimStart().startsWith("```") &&
      !lines[index].trim().startsWith("|") &&
      !/^(#{1,4})\s+/.test(lines[index]) &&
      !bullet.test(lines[index]) &&
      !ordered.test(lines[index])
    ) {
      paragraph.push(lines[index])
      index += 1
    }
    blocks.push(
      <p key={`p-${blocks.length}`} className="leading-relaxed">
        {renderInline(paragraph.join("\n"), `p-${blocks.length}`)}
      </p>
    )
  }

  return <div className="space-y-1.5 text-sm">{blocks}</div>
}

function cnList(isOrdered: boolean): string {
  return isOrdered
    ? "my-1.5 list-decimal space-y-0.5"
    : "my-1.5 list-disc space-y-0.5"
}
