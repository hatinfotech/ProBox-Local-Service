const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('localService', {
  initial: () => ipcRenderer.invoke('initial'),
  start: origins => ipcRenderer.invoke('start', origins),
  stop: () => ipcRenderer.invoke('stop'),
  copyToken: () => ipcRenderer.invoke('copy-token'),
  onStatus: callback => ipcRenderer.on('status', (_, data) => callback(data)),
});
