import { contextBridge } from "electron";

const api = Object.freeze({
  product: "freestudio",
  platform: process.platform,
});

contextBridge.exposeInMainWorld("freestudio", api);
