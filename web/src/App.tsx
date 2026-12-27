import exampleGraphJson from "../public/examples/three-tier.json?raw";
import { GraphView } from "./GraphView";

const actions = [
  {
    name: "Capture",
    description:
      "Turn a diagram image, Terraform, repository or plain text into one typed graph. Every node and connection records its source and whether it was observed, inferred or stated by the user.",
  },
  {
    name: "Morph",
    description:
      "Create graph variants—another cloud, serverless, cheaper or agent-ready—and compare them side by side on cost, risk and effort.",
  },
  {
    name: "Stress",
    description:
      "Run scenarios like region loss, traffic growth, attack paths and cost targets. Numbers are calculated from the graph; the model explains them and proposes fixes.",
  },
  {
    name: "Ship",
    description:
      "Export Terraform, decision records and a report, or open a pull request. Nothing is labelled valid until the real tool has checked it.",
  },
];

const exampleGraph: unknown = JSON.parse(exampleGraphJson);

export function App() {
  return (
    <main className="page-shell">
      <header className="masthead">
        <p className="wordmark">Archmorph</p>
        <p className="release-status">In development</p>
      </header>

      <section className="hero" aria-labelledby="page-title">
        <p className="eyebrow">A neutral place to think</p>
        <h1 id="page-title">Reshape any system. Test before you build.</h1>
        <p className="promise">
          One live model of a system that you can reshape in any direction and test before you
          build.
        </p>
      </section>

      <section className="example-section" aria-labelledby="example-title">
        <div className="section-heading">
          <div>
            <p className="eyebrow">Try the graph explorer</p>
            <h2 id="example-title">Explore an example</h2>
          </div>
          <p className="planned-note">Synthetic three-tier architecture</p>
        </div>
        <GraphView graph={exampleGraph} />
      </section>

      <section className="actions" aria-labelledby="actions-title">
        <div className="section-heading">
          <div>
            <p className="eyebrow">From first sketch to checked output</p>
            <h2 id="actions-title">Four actions. One live model.</h2>
          </div>
          <p className="planned-note">These capabilities are planned.</p>
        </div>

        {/* biome-ignore lint/a11y/noRedundantRoles: Safari needs this role when list markers are hidden. */}
        <ol className="action-grid" role="list">
          {actions.map((action, index) => (
            <li className="action-card" key={action.name}>
              <div className="card-heading">
                <span className="action-number" aria-hidden="true">
                  0{index + 1}
                </span>
                <p className="planned-status">Planned</p>
              </div>
              <h3>{action.name}</h3>
              <p>{action.description}</p>
            </li>
          ))}
        </ol>
      </section>

      <footer className="page-footer">
        <p>Explore the synthetic graph above. Capture, Morph, Stress, and Ship are planned.</p>
      </footer>
    </main>
  );
}
