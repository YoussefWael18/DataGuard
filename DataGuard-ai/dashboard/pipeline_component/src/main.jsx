// Minimal Streamlit component bridge (protocol version 1). Streamlit sends "streamlit:render" with the
// arguments; the component sends its value back with "streamlit:setComponentValue". No helper library.
// One bundle, five views: story, decision, quality, lineage and the pipeline strip (default).
import React from "react";
import { createRoot } from "react-dom/client";
import Story from "./Story.jsx";
import { DecisionView, MapView, QualityView, Strip } from "./Panels.jsx";
import "./styles.css";

const container = document.getElementById("root");
const root = createRoot(container);
// Streamlit sends the arguments again on every rerun. The same story object is reused so the story keeps its place.
let story = { text: "", value: null };

function send(type, payload = {}) {
  window.parent.postMessage({ isStreamlitMessage: true, type, ...payload }, "*");
}
const select = (value) => send("streamlit:setComponentValue", { value: { ...value, n: Date.now() }, dataType: "json" });

// The frame always follows the height of its content. In full screen the size belongs to the browser.
new ResizeObserver(() => {
  if (!document.fullscreenElement) send("streamlit:setFrameHeight", { height: Math.ceil(container.offsetHeight) });
}).observe(container);

function view(args) {
  if (args.view === "story") {
    const text = JSON.stringify(args.story);
    if (text !== story.text) story = { text, value: args.story };
    return <Story key={args.story.meta.run_id} story={story.value} onOpen={() => select({ page: args.openPage })} />;
  }
  if (args.view === "decision") return <DecisionView key={args.task.id} task={args.task} />;
  if (args.view === "quality") return <QualityView quality={args.quality} />;
  if (args.view === "lineage") {
    return <MapView nodes={args.nodes || []} edges={args.edges || []} selected={args.selected || null}
      highlightNodes={args.highlightNodes || []} highlightEdges={args.highlightEdges || []} onSelect={(node) => select({ node })} />;
  }
  return <Strip steps={args.steps || []} next={args.next || ""} onSelect={(page) => select({ page })} />;
}

window.addEventListener("message", (event) => {
  if (event.data && event.data.type === "streamlit:render") root.render(view(event.data.args || {}));
});

send("streamlit:componentReady", { apiVersion: 1 });
