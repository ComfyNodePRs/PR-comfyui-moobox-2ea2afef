import { app } from "../../scripts/app.js";
import { managerAvailable } from "./bridge.js";
import { managerAppUrl } from "./modernui.js";
import "./styles.js";

const TITLE = "MooBox LM";
const openManager = () => window.open(managerAppUrl(import.meta.url), "_blank", "noopener");

// The classic menu (Comfy.UseNewMenu = Disabled) hides the action bar, so it gets a plain button of its own.
function classicButton() {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "mb-launcher";
  button.title = TITLE;
  const icon = document.createElement("i");
  icon.className = "mb-logo";
  button.append(icon, TITLE);
  button.addEventListener("click", openManager);
  return button;
}

// The action bar reads actionBarButtons only when an extension registers, so the button is registered once the
// manager probe found MooBox LM; without the manager (MOOBOX_MANAGER=0) there is no button.
app.registerExtension({
  name: "MooBox.Launcher",
  setup() {
    void managerAvailable().then((found) => {
      if (!found) return;
      app.ui.menuContainer.append(classicButton());
      app.registerExtension({
        name: "MooBox.Launcher.Button",
        actionBarButtons: [{ icon: "mb-logo", tooltip: TITLE, onClick: openManager }],
      });
    });
  },
});
