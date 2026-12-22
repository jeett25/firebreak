import * as actions from '../services/actionService.js';
import * as incidents from '../services/incidentService.js';

export async function list(req, res) {
  res.json(await incidents.listIncidents(req.valid.query));
}

export async function get(req, res) {
  res.json(await incidents.getIncident(req.params.id));
}

export async function create(req, res) {
  // 200 rather than 201 when a fingerprint matched an open incident: nothing was
  // created, and the agent can tell the difference without parsing the body.
  const { incident, created } = await incidents.createIncident(req.valid.body, req.user);
  res.status(created ? 201 : 200).json({ incident, created });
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

export async function savePostmortemDraft(req, res) {
  const incident = await incidents.savePostmortemDraft(req.params.id, req.valid.body, req.user);
  res.json({ incident });
}

export async function acceptPostmortemDraft(req, res) {
  const incident = await incidents.acceptPostmortemDraft(req.params.id, req.valid.body, req.user);
  res.json({ incident });
}

export async function addFinding(req, res) {
  const { event, created } = await incidents.addFinding(req.params.id, req.valid.body, req.user);
  res.status(created ? 201 : 200).json({ event, created });
}

export async function createAction(req, res) {
  const { action, created } = await actions.createAction(req.params.id, req.valid.body, req.user);
  res.status(created ? 201 : 200).json({ action, created });
}

export async function listActions(req, res) {
  res.json({ items: await actions.listActionsForIncident(req.params.id) });
}

export async function getAction(req, res) {
  res.json({ action: await actions.getAction(req.params.id) });
}

export async function decideAction(req, res) {
  res.json({ action: await actions.decideAction(req.params.id, req.valid.body, req.user) });
}

export async function reportActionResult(req, res) {
  res.json({ action: await actions.reportResult(req.params.id, req.valid.body, req.user) });
}

export async function stats(_req, res) {
  res.json(await incidents.getStats());
}
