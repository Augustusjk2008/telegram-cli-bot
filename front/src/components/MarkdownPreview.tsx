import { Children, isValidElement, type ComponentPropsWithoutRef, type ReactNode, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { CheckCheck, Copy } from "lucide-react";
import "katex/dist/katex.min.css";
import rehypeKatex from "rehype-katex";
import rehypeRaw from "rehype-raw";
import rehypeSanitize from "rehype-sanitize";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import { copyText } from "../utils/clipboard";
import { isExternalHref, isLikelyLocalFileHref, isSafeMarkdownHref } from "../utils/fileLinks";
import { normalizeLatexMathDelimiters } from "../markdown/latexDelimiters";
import { remarkPunctuationStrong } from "../markdown/punctuationStrong";
import { getCachedMermaidRender, mermaidAppearance, renderMermaidSingleFlight } from "../markdown/mermaidRenderer";
import { useResolvedAppearance } from "../theme/appearanceRuntime";

type Props = {
  content: string;
  variant?: "preview" | "desktop-preview";
  onFileLinkClick?: (href: string) => void;
  resolveImageSrc?: (src: string) => string;
};

type MarkdownContentProps = {
  content: string;
  variant?: "preview" | "desktop-preview" | "chat";
  onFileLinkClick?: (href: string) => void;
  resolveImageSrc?: (src: string) => string;
};

function safeUrlTransform(url: string) {
  return isSafeMarkdownHref(url) ? url : "";
}

const MARKDOWN_REMARK_PLUGINS = [remarkGfm, remarkMath, remarkPunctuationStrong];
const MARKDOWN_REHYPE_PLUGINS = [rehypeKatex];
const MARKDOWN_PREVIEW_REHYPE_PLUGINS = [rehypeRaw, rehypeSanitize, rehypeKatex];

function markdownTextAlign(node: unknown) {
  const align = (node as { properties?: { align?: unknown } } | undefined)?.properties?.align;
  return align === "left" || align === "center" || align === "right" || align === "justify"
    ? align
    : undefined;
}

function stringifyCodeChildren(children: ReactNode) {
  if (Array.isArray(children)) {
    return children.map((item) => stringifyCodeChildren(item)).join("");
  }
  return typeof children === "string" ? children : String(children ?? "");
}

function MermaidDiagram({ code, isChat }: { code: string; isChat: boolean }) {
  const appearance = useResolvedAppearance();
  const palette = mermaidAppearance(appearance);
  const diagramIdRef = useRef(`mermaid-${Math.random().toString(36).slice(2)}`);
  const [rendered, setRendered] = useState(() => {
    const cached = getCachedMermaidRender(code, diagramIdRef.current, palette);
    return { code, paletteKey: palette.key, svg: cached?.svg || "", error: cached?.error || "" };
  });

  useEffect(() => {
    const cached = getCachedMermaidRender(code, diagramIdRef.current, palette);
    if (cached) {
      setRendered({ code, paletteKey: palette.key, ...cached });
      return;
    }

    let active = true;
    setRendered((current) => (
      current.code === code && current.paletteKey === palette.key && !current.svg && !current.error
        ? current
        : { code, paletteKey: palette.key, svg: "", error: "" }
    ));

    const timer = window.setTimeout(() => { void renderMermaidSingleFlight(code, diagramIdRef.current, palette)
      .then((next) => {
        if (!active) {
          return;
        }
        setRendered({ code, paletteKey: palette.key, ...next });
      }); }, 100);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [code, palette.key]);

  const matches = rendered.code === code && rendered.paletteKey === palette.key;
  const svg = matches ? rendered.svg : "";
  const error = matches ? rendered.error : "";

  if (error) {
    return (
      <div
        data-mermaid-wrapper="true"
        className={isChat
          ? "rounded-xl border border-dashed border-[var(--status-warning-border)] bg-[var(--status-warning-bg)] px-4 py-3 text-sm text-[var(--status-warning)]"
          : "my-4 rounded-xl border border-dashed border-[var(--status-warning-border)] bg-[var(--status-warning-bg)] px-4 py-3 text-sm text-[var(--status-warning)]"}
      >
        <div className="mb-2 font-medium">{error}</div>
        <pre className="min-w-0 overflow-x-auto whitespace-pre-wrap break-all rounded-lg bg-[var(--code-bg)] px-3 py-2 font-mono text-[13px] leading-6 text-[var(--code-text)]">
          {code}
        </pre>
      </div>
    );
  }

  if (!svg) {
    return (
      <div
        data-mermaid-wrapper="true"
        className={isChat
          ? "rounded-xl border border-dashed border-[var(--accent-outline)] bg-[var(--accent-soft)] px-4 py-3 text-sm text-[var(--muted)]"
          : "my-4 rounded-xl border border-dashed border-[var(--accent-outline)] bg-[var(--accent-soft)] px-4 py-3 text-sm text-[var(--muted)]"}
      >
        正在渲染 Mermaid 图表...
      </div>
    );
  }

  return (
    <div
      data-mermaid-wrapper="true"
      data-mermaid-diagram="true"
      aria-label="Mermaid 图表"
      className={isChat
        ? "overflow-auto rounded-xl border border-[var(--border)] bg-[var(--diagram-background)] px-3 py-3 [&_svg]:h-auto [&_svg]:max-w-full"
        : "my-4 overflow-auto rounded-xl border border-[var(--border)] bg-[var(--diagram-background)] px-3 py-3 [&_svg]:h-auto [&_svg]:max-w-full"}
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  );
}

type MarkdownCodeProps = ComponentPropsWithoutRef<"code"> & {
  node?: unknown;
  isChat: boolean;
};

type MarkdownPreChildProps = ComponentPropsWithoutRef<"code"> & {
  "data-mermaid-wrapper"?: boolean | string;
};

function MarkdownCode({ className, children, node: _node, isChat, ...props }: MarkdownCodeProps) {
  const codeText = stringifyCodeChildren(children).replace(/\n$/, "");
  if (className?.includes("language-mermaid")) {
    return <MermaidDiagram code={codeText} isChat={isChat} />;
  }

  const hasLanguageClass = Boolean(className && className.includes("language-"));
  if (hasLanguageClass) {
    return (
      <code
        className="block overflow-x-auto rounded-xl border border-[var(--code-border)] bg-[var(--code-bg)] px-4 py-3 font-mono text-[13px] leading-6 text-[var(--code-text)]"
        {...props}
      >
        {children}
      </code>
    );
  }

  return (
    <code
      className="whitespace-pre-wrap break-all rounded-md bg-[var(--chat-markdown-accent-soft,var(--accent-soft))] px-1.5 py-0.5 font-mono text-[0.92em] text-[var(--chat-markdown-accent,var(--accent))]"
      {...props}
    >
      {children}
    </code>
  );
}

function MarkdownPre({
  children,
  isChat,
}: {
  children: ReactNode;
  isChat: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const [copyFailed, setCopyFailed] = useState(false);
  const copyFeedbackTimerRef = useRef<number | null>(null);
  const childNodes = Children.toArray(children);
  const firstChild = childNodes[0];
  const firstChildElement = isValidElement<MarkdownPreChildProps>(firstChild) ? firstChild : null;

  useEffect(() => () => {
    if (copyFeedbackTimerRef.current !== null) {
      window.clearTimeout(copyFeedbackTimerRef.current);
    }
  }, []);

  if (
    childNodes.length === 1
    && firstChildElement
    && Boolean(firstChildElement.props["data-mermaid-wrapper"])
  ) {
    return <>{firstChild}</>;
  }

  const codeText = childNodes.length === 1 && firstChildElement
    ? stringifyCodeChildren(firstChildElement.props.children).replace(/\n$/, "")
    : stringifyCodeChildren(children).replace(/\n$/, "");

  if (firstChildElement?.props.className?.includes("language-mermaid")) {
    return <MermaidDiagram code={codeText} isChat={isChat} />;
  }

  const copyButtonLabel = copied ? "已复制代码块" : "复制代码块";
  const handleCopyCode = async () => {
    if (copied) {
      return;
    }

    const ok = await copyText(codeText);
    if (!ok) {
      setCopyFailed(true);
      return;
    }

    setCopyFailed(false);
    setCopied(true);
    if (copyFeedbackTimerRef.current !== null) {
      window.clearTimeout(copyFeedbackTimerRef.current);
    }
    copyFeedbackTimerRef.current = window.setTimeout(() => {
      setCopied(false);
      copyFeedbackTimerRef.current = null;
    }, 2000);
  };

  return (
    <div className={isChat ? "group relative min-w-0 overflow-hidden rounded-xl border border-[var(--code-border)] bg-[var(--code-bg)]" : "group relative my-4 min-w-0 overflow-hidden rounded-xl border border-[var(--code-border)] bg-[var(--code-bg)]"}>
      <button
        type="button"
        aria-label={copyButtonLabel}
        title={copyButtonLabel}
        disabled={copied}
        onClick={() => {
          void handleCopyCode();
        }}
        className={copied
          ? "absolute right-2 top-2 z-10 inline-flex h-7 w-7 items-center justify-center rounded-md border border-[var(--accent-outline)] bg-[var(--accent-soft)] text-[var(--accent)] transition-colors disabled:cursor-not-allowed"
          : "absolute right-2 top-2 z-10 inline-flex h-7 w-7 items-center justify-center rounded-md border border-[var(--code-copy-border)] bg-[var(--code-copy-bg)] text-[var(--code-copy-text)] opacity-0 transition-colors hover:bg-[var(--code-copy-bg-hover)] focus-visible:opacity-100 group-hover:opacity-100"}
      >
        {copied ? <CheckCheck className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
      </button>
      {copyFailed ? (
        <div className="absolute right-2 top-10 z-10 rounded-md border border-[var(--status-danger-border)] bg-[var(--surface-overlay)] px-2 py-1 text-xs text-[var(--status-danger)]">
          复制失败，请检查剪贴板权限
        </div>
      ) : null}
      <pre className="min-w-0 overflow-x-auto">
        <code className="block bg-transparent px-4 py-3 pr-12 font-mono text-[13px] leading-6 text-[var(--code-text)]">
          {codeText}
        </code>
      </pre>
    </div>
  );
}

export function MarkdownContent({ content, variant = "preview", onFileLinkClick, resolveImageSrc }: MarkdownContentProps) {
  const isChat = variant === "chat";
  const isDesktopPreview = variant === "desktop-preview";
  const normalizedContent = normalizeLatexMathDelimiters(content);
  const lastLocalLinkActivationRef = useRef<{ href: string; at: number } | null>(null);
  const onFileLinkClickRef = useRef(onFileLinkClick);
  const hasFileLinkHandler = Boolean(onFileLinkClick);
  useLayoutEffect(() => {
    onFileLinkClickRef.current = onFileLinkClick;
  }, [onFileLinkClick]);
  const containerClassName = isChat
    ? "chat-body-content chat-markdown-content min-w-0 w-full text-[var(--chat-markdown-text,var(--text))]"
    : isDesktopPreview
      ? "markdown-preview-scroll h-full overflow-auto rounded-xl bg-transparent px-5 py-4 text-[15px] leading-7 text-[var(--chat-markdown-text,var(--text))]"
      : "max-h-[50vh] overflow-auto rounded-xl bg-transparent px-5 py-4 text-[15px] leading-7 text-[var(--chat-markdown-text,var(--text))]";

  // Component types must stay referentially stable: a new function per render makes React
  // remount every rendered element, replacing the text nodes and clearing any text selection.
  const components = useMemo<Components>(() => {
    function activateLocalLink(
      event: { preventDefault: () => void; stopPropagation: () => void },
      href: string,
    ) {
      event.preventDefault();
      event.stopPropagation();
      const onFileLinkClick = onFileLinkClickRef.current;
      if (!onFileLinkClick) {
        return;
      }

      const now = Date.now();
      const lastActivation = lastLocalLinkActivationRef.current;
      if (lastActivation && lastActivation.href === href && now - lastActivation.at < 400) {
        return;
      }

      lastLocalLinkActivationRef.current = { href, at: now };
      onFileLinkClick(href);
    }

    return {
      h1: ({ children, node }) => <h1 style={{ textAlign: markdownTextAlign(node) }} className={isChat ? "break-words text-3xl font-semibold tracking-tight [overflow-wrap:anywhere]" : "mb-4 break-words text-3xl font-semibold tracking-tight [overflow-wrap:anywhere]"}>{children}</h1>,
      h2: ({ children, node }) => <h2 style={{ textAlign: markdownTextAlign(node) }} className={isChat ? "break-words text-2xl font-semibold tracking-tight [overflow-wrap:anywhere]" : "mb-3 mt-8 break-words text-2xl font-semibold tracking-tight [overflow-wrap:anywhere]"}>{children}</h2>,
      h3: ({ children, node }) => <h3 style={{ textAlign: markdownTextAlign(node) }} className={isChat ? "break-words text-xl font-semibold [overflow-wrap:anywhere]" : "mb-3 mt-6 break-words text-xl font-semibold [overflow-wrap:anywhere]"}>{children}</h3>,
      h4: ({ children, node }) => <h4 style={{ textAlign: markdownTextAlign(node) }} className={isChat ? "break-words text-lg font-semibold [overflow-wrap:anywhere]" : "mb-2 mt-5 break-words text-lg font-semibold [overflow-wrap:anywhere]"}>{children}</h4>,
      p: ({ children, node }) => <p style={{ textAlign: markdownTextAlign(node) }} className={isChat ? "break-words [overflow-wrap:anywhere]" : "my-3 break-words [overflow-wrap:anywhere]"}>{children}</p>,
      ul: ({ children }) => <ul className={isChat ? "list-disc space-y-2 pl-6" : "my-4 list-disc space-y-2 pl-6"}>{children}</ul>,
      ol: ({ children, node: _node, ...props }) => <ol {...props} className={isChat ? "list-decimal space-y-2 pl-6" : "my-4 list-decimal space-y-2 pl-6"}>{children}</ol>,
      li: ({ children }) => <li className="break-words pl-1 [overflow-wrap:anywhere]">{children}</li>,
      blockquote: ({ children }) => (
        <blockquote className={isChat
          ? "break-words border-l-4 border-[var(--chat-markdown-accent-outline,var(--accent-outline))] bg-[var(--chat-markdown-card,var(--surface-strong))] px-4 py-3 text-[var(--chat-markdown-muted,var(--muted))] [overflow-wrap:anywhere]"
          : "my-5 break-words border-l-4 border-[var(--chat-markdown-accent-outline,var(--accent-outline))] bg-[var(--chat-markdown-card,var(--surface-strong))] px-4 py-3 text-[var(--chat-markdown-muted,var(--muted))] [overflow-wrap:anywhere]"}
        >
          {children}
        </blockquote>
      ),
      a: ({ href, children }) => {
        const nextHref = href || "";
        const handleFileLink = Boolean(hasFileLinkHandler && nextHref && isLikelyLocalFileHref(nextHref));

        return (
          <a
            className="break-all font-medium text-[var(--chat-markdown-accent,var(--accent))] underline decoration-[var(--chat-markdown-accent-outline,var(--accent-outline))] underline-offset-4"
            data-local-file-href={handleFileLink ? nextHref : undefined}
            href={nextHref || undefined}
            rel={handleFileLink ? undefined : "noreferrer"}
            target={handleFileLink ? undefined : "_blank"}
            onMouseDown={handleFileLink ? (event) => {
              activateLocalLink(event, nextHref);
            } : undefined}
            onClick={handleFileLink ? (event) => {
              activateLocalLink(event, nextHref);
            } : undefined}
          >
            {children}
          </a>
        );
      },
      pre: ({ children }) => <MarkdownPre isChat={isChat}>{children}</MarkdownPre>,
      code: ({ node, className, children, ...props }) => (
        <MarkdownCode node={node} className={className} isChat={isChat} {...props}>
          {children}
        </MarkdownCode>
      ),
      table: ({ children }) => (
        <div className={isChat ? "overflow-x-auto" : "my-5 overflow-x-auto"}>
          <table className="min-w-full border-collapse overflow-hidden rounded-xl border border-[var(--chat-markdown-border,var(--border))] bg-[var(--chat-markdown-surface,var(--surface))] text-[var(--chat-markdown-text,var(--text))]">
            {children}
          </table>
        </div>
      ),
      thead: ({ children }) => <thead className="bg-[var(--chat-markdown-accent-soft,var(--accent-soft))]">{children}</thead>,
      tbody: ({ children }) => <tbody>{children}</tbody>,
      tr: ({ children }) => <tr className="border-b border-[var(--chat-markdown-border,var(--border))] last:border-b-0">{children}</tr>,
      th: ({ children }) => <th className="break-words px-3 py-2 text-left text-sm font-semibold [overflow-wrap:anywhere]">{children}</th>,
      td: ({ children }) => <td className="break-words px-3 py-2 align-top text-sm [overflow-wrap:anywhere]">{children}</td>,
      hr: () => <hr className={isChat ? "border-0 border-t border-[var(--chat-markdown-border,var(--border))]" : "my-6 border-0 border-t border-[var(--chat-markdown-border,var(--border))]"} />,
      img: ({ src, alt, width, height }) => {
        const rawSrc = src || "";
        const resolvedSrc = rawSrc
          ? resolveImageSrc?.(rawSrc) || (isSafeMarkdownHref(rawSrc) && isExternalHref(rawSrc) ? rawSrc : "")
          : "";

        if (resolvedSrc) {
          return (
            <span className={isChat ? "my-2 block" : "my-4 block"}>
              <img
                src={resolvedSrc}
                alt={alt || rawSrc || "Markdown 图片"}
                width={width}
                height={height}
                loading="lazy"
                decoding="async"
                className="inline-block h-auto max-w-full rounded-lg border border-[var(--chat-markdown-border,var(--border))] bg-[var(--chat-markdown-surface,var(--surface))]"
              />
              {alt ? (
                <span className="mt-2 block text-xs leading-5 text-[var(--chat-markdown-muted,var(--muted))]">{alt}</span>
              ) : null}
            </span>
          );
        }

        return (
          <span className={isChat
            ? "block rounded-xl border border-dashed border-[var(--chat-markdown-accent-outline,var(--accent-outline))] bg-[var(--chat-markdown-accent-soft,var(--accent-soft))] px-4 py-3 text-sm text-[var(--chat-markdown-muted,var(--muted))]"
            : "my-4 block rounded-xl border border-dashed border-[var(--chat-markdown-accent-outline,var(--accent-outline))] bg-[var(--chat-markdown-accent-soft,var(--accent-soft))] px-4 py-3 text-sm text-[var(--chat-markdown-muted,var(--muted))]"}
          >
            <span className="mr-2 font-medium text-[var(--chat-markdown-text,var(--text))]">图片路径</span>
            <span className="break-all">{rawSrc || alt || "(未提供路径)"}</span>
          </span>
        );
      },
    };
  }, [hasFileLinkHandler, isChat, resolveImageSrc]);

  return (
    <div className={containerClassName}>
      <ReactMarkdown
        remarkPlugins={MARKDOWN_REMARK_PLUGINS}
        rehypePlugins={isChat ? MARKDOWN_REHYPE_PLUGINS : MARKDOWN_PREVIEW_REHYPE_PLUGINS}
        urlTransform={safeUrlTransform}
        components={components}
      >
        {normalizedContent}
      </ReactMarkdown>
    </div>
  );
}

export function MarkdownPreview({ content, variant = "preview", onFileLinkClick, resolveImageSrc }: Props) {
  return (
    <MarkdownContent
      content={content}
      variant={variant}
      onFileLinkClick={onFileLinkClick}
      resolveImageSrc={resolveImageSrc}
    />
  );
}
