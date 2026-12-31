"use strict";
// Choice of the file systems

const KIND = {
  zfs: "ZFS",
  btrfs: "Btrfs",
  nfs: "NFS",
  nfs4: "NFS",
  cifs: "SMB",
  smb3: "SMB",
  vfat: "FAT",
  "fuse.mergerfs": "mergerfs",
  xfs: "XFS",
};
/** The file systems somebody chose, as far as changed. Empty while GiggleScope chooses. */
const mounts = () =>
  listOf("MOUNTS").map(x => {
    const i = x.indexOf("=");
    return [x.slice(0, i), x.slice(i + 1)];
  });
const chosenMounts = () => mounts().length > 0;
/** All file systems with their name and whether they are shown. Chosen folders that are not mounted come last. */
function mountRows() {
  const own = new Map(mounts().map(([n, p]) => [p, n])),
    all = FS?.mounts || [];
  return [
    ...all.map(m => ({...m, on: own.size ? own.has(m.path) : m.pick, name: own.get(m.path) || m.title})),
    ...[...own].filter(([p]) => !all.some(m => m.path === p)).map(([path, name]) => ({path, name, kind: "", on: true})),
  ];
}
/** Notes the choice in the table. */
function readMounts() {
  const rows = [...main.querySelectorAll(".mounts [data-path]")].filter(r => r.querySelector("[data-mount1]").checked);
  change(
    "MOUNTS",
    rows
      .map(
        r =>
          `${
            r.querySelector("[data-mname]").value.replace(/[,=]/g, " ").trim() || r.dataset.path.split("/").pop() || say("System")
          }=${r.dataset.path}`,
      )
      .join(","),
  );
}
