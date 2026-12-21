import * as incidents from '../services/incidentService.js';

export async function list(req, res) {
  res.json(await incidents.listIncidents(req.valid.query));
}

export async function get(req, res) {
  res.json(await incidents.getIncident(req.params.id));
}

export async function create(req, res) {
  const incident = await incidents.createIncident(req.valid.body, req.user);
  res.status(201).json({ incident });
}

export async function update(req, res) {
  res.json({ incident: await incidents.updateIncident(req.params.id, req.valid.body, req.user) });
}

export async function takeCommand(req, res) {
  res.json({ incident: await incidents.takeCommand(req.params.id, req.valid.body, req.user) });
}

export async function transition(req, res) {
  res.json({ incident: await incidents.transition(req.params.id, req.valid.body, req.user) });
}

export async function addNote(req, res) {
  const event = await incidents.addNote(req.params.id, req.valid.body, req.user);
  res.status(201).json({ event });
}

export async function savePostmortem(req, res) {
  res.json({ incident: await incidents.savePostmortem(req.params.id, req.valid.body, req.user) });
}

export async function stats(_req, res) {
  res.json(await incidents.getStats());
}
