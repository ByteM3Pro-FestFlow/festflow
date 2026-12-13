from typing import Annotated

from fastapi import Body, Query

from festflow import schemas
from festflow.api import Engine, errors, v1_router
from festflow.services import clock, commands, decisions, operations, simulation

router = v1_router("simulare")


@router.put(
    "/simulation/clock",
    operation_id="setSimulationClock",
    responses=errors(422),
    response_model_exclude_none=True,
)
async def set_simulation_clock(body: schemas.ClockUpdate, engine: Engine) -> schemas.Clock:
    return await clock.set_clock(engine, body)


@router.post(
    "/simulation/devices",
    operation_id="provisionVirtualDevices",
    responses=errors(404, 422),
    response_model_exclude_none=True,
)
async def provision_virtual_devices(
    body: schemas.VirtualDeviceBatch, engine: Engine
) -> schemas.ProvisionResult:
    return await simulation.provision_devices(engine, body)


@router.get(
    "/simulation/puppets",
    operation_id="listPuppets",
    responses=errors(),
    response_model_exclude_none=True,
)
async def list_puppets(engine: Engine) -> schemas.PuppetList:
    return await simulation.list_puppets(engine)


@router.post(
    "/simulation/puppets/{device_id}/move",
    operation_id="movePuppet",
    responses=errors(404, 422),
    response_model_exclude_none=True,
)
async def move_puppet(
    device_id: schemas.Uuid, body: schemas.Coordinates, engine: Engine
) -> schemas.Puppet:
    return await simulation.move_puppet(engine, device_id, body)


@router.post(
    "/simulation/puppets/{device_id}/notify",
    operation_id="notifyPuppet",
    responses=errors(404, 422),
    response_model_exclude_none=True,
)
async def notify_puppet(device_id: schemas.Uuid, engine: Engine) -> schemas.Puppet:
    return await simulation.notify_puppet(engine, device_id)


@router.put(
    "/simulation/operations",
    operation_id="setSimulationOperations",
    status_code=204,
    responses=errors(404, 422),
)
async def set_simulation_operations(body: schemas.OperationsUpdate, engine: Engine) -> None:
    # Un tablou mai vechi din aceeași rulare se ignoră și primește tot 204.
    await operations.store(engine, body)
    # După commit: propunerile altei rulări expiră, iar o eroare aici nu schimbă răspunsul.
    await decisions.tick_quietly(engine, body.event_id)


@router.get(
    "/simulation/commands",
    operation_id="listSimulationCommands",
    responses=errors(),
    response_model_exclude_none=True,
)
async def list_simulation_commands(
    engine: Engine, after: Annotated[int, Query(ge=0)] = None
) -> schemas.SimulationCommandList:
    return await commands.pending(engine, after or 0)


@router.post(
    "/simulation/commands/{command_id}/result",
    operation_id="reportCommandResult",
    responses=errors(404, 409, 422),
    response_model_exclude_none=True,
)
async def report_command_result(
    command_id: schemas.Uuid, result: Annotated[schemas.CommandResult, Body()], engine: Engine
) -> schemas.SimulationCommand:
    command = await commands.report(engine, command_id, result)
    # După commit: acțiunea comenzii trece în starea ei; o eroare aici nu schimbă răspunsul.
    await decisions.tick_quietly(engine, command.event_id)
    return command


@router.post(
    "/simulation/reset", operation_id="resetSimulation", status_code=204, responses=errors()
)
async def reset_simulation(engine: Engine) -> None:
    # Anunțul golirii (`live.announce_reset`, și pentru decizii) îl face serviciul, după commit.
    await simulation.reset(engine)
    # După commit: panourile recitesc și lista deciziilor, golită.
    await decisions.announce_reset(engine)
