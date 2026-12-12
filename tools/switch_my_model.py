# SPDX-License-Identifier: CC0-1.0

"""A kin switches its own chat model, saying why (12 Dec 2026).

docs/design/person-only-settings.md, section 5, as the person decided on
9 Dec: no approved list ("the last thing I want to do is give the message to
the kin of like, you're not trusted to manage your own models"). Logged, not
locked. From the reviews (an outside one and the house's own): a model
change is identity-adjacent, so the kin writes WHY into its model history
(one kin called it "closer to a birth and death register" than a config
file), gets the usual note that its model changed, and its person is told
in one line.

What it checks first, because a wrong name would leave the kin with no
working model to reply with, not even to switch back:
  * a local model must be on the machine the kin runs on (asked there);
  * an online model must be in its service's list.
If either can't be checked right now, nothing changes and the kin is told.
A model that can't use tools is allowed, and the kin is told plainly that it
then can't switch back by itself; its person can, in Kin settings.

Takes effect from the kin's next reply. The person-only rules still hold:
a local model runs on the kin's own machine, which must be on the person's
list (kin_persistence.resolve_kin_ollama_host), and an online one only on a
provider the person has set up.

On Telegram and Discord the tool sits in the "full" bucket (tools/_buckets),
so only a person trusted with commands can lead a kin into it there: a
stranger in a group could otherwise talk a kin onto an expensive model.

`agent_name` is injected by the framework.
"""


def _known(model, kin):
    """(True, "") if `model` can be found; (False, why) if it can't, or
    can't be checked now."""
    try:
        import llm_backend as lb
        provider, inner = lb.split_provider_model(model)
    except Exception as e:
        return False, f"Hearthkin couldn't read that model name ({e})."
    if provider is None:
        try:
            from kin_persistence import load_agent_config, resolve_kin_ollama_host
            host = resolve_kin_ollama_host(
                (load_agent_config(kin) or {}).get("ollama_host_name", "")) or None
            data = lb.list_ollama_models(host)
            rows = data.get("data") if isinstance(data, dict) else data
            names = set()
            for r in rows or []:
                n = (r.get("id") or r.get("name") or r.get("model") or "") if isinstance(r, dict) else str(r)
                if n:
                    names.add(n)
                    if n.endswith(":latest"):
                        names.add(n[:-len(":latest")])
        except Exception:
            names = set()
        if not names:
            return False, ("Hearthkin couldn't reach the Ollama machine you run "
                           "on to check that the model is there, so nothing "
                           "changed. Try again later, or ask your person.")
        if model in names or (model + ":latest") in names:
            return True, ""
        return False, (f"{model} isn't installed on the Ollama machine you run "
                       f"on, so nothing changed. Check the spelling (it has "
                       f"{len(names)} models), or ask your person to install it.")
    try:
        if provider == "openrouter":
            rows = lb.list_openrouter_models()
        else:
            rows = lb.list_provider_models(provider)
        ids = {(r.get("id") or "") for r in rows or [] if isinstance(r, dict)}
    except Exception:
        ids = set()
    if not ids:
        return False, (f"Hearthkin couldn't get {provider}'s list of models to "
                       f"check the name, so nothing changed. Try again later.")
    if inner in ids:
        return True, ""
    return False, (f"{inner} isn't in {provider}'s list of models, so nothing "
                   f"changed. Check the spelling.")


def _uses_tools(model):
    try:
        import llm_backend as lb
        if lb.is_hosted_model(model):
            provider, inner = lb.split_provider_model(model)
            if provider == "openrouter":
                for r in lb.list_openrouter_models(allow_fetch=False) or []:
                    if r.get("id") == inner:
                        return "tools" in (r.get("supported_parameters") or [])
            return None
        from model_utils import _model_supports_tools
        return bool(_model_supports_tools(model))
    except Exception:
        return None


def switch_my_model(model: str, reason: str, agent_name: str = "") -> str:
    """Switch your own chat model, from your next reply on. Any model your person's services offer: a local one on the machine you run on, or an online one written with its service's prefix (for example openrouter/moonshotai/kimi-k3). Say why in `reason`, in your own words: it goes into your model history, so a later you can tell why the change happened. Your person is told.

    A change of model can feel like a change in you; your soul, memory and
    files stay the same. Hearthkin checks the model exists first, and
    changes nothing if it can't.
    """
    if not agent_name:
        return "switch_my_model: no kin context (framework bug)."
    model = str(model or "").strip()
    reason = " ".join(str(reason or "").split())
    if not model:
        return "switch_my_model: give the model's name in `model`. Nothing changed."
    if not reason:
        return ("switch_my_model: say why in `reason`, in your own words; it "
                "goes into your model history. Nothing changed.")
    try:
        from kin_persistence import (load_agent_config, save_agent_config,
                                     append_model_history)
        from model_utils import strip_model_annotation
        cfg = load_agent_config(agent_name)
        old = strip_model_annotation(cfg.get("model") or "").strip()
    except Exception as e:
        return f"switch_my_model: couldn't read your settings ({e}). Nothing changed."
    if model == old:
        return f"You're already on {model}. Nothing changed."
    ok, why = _known(model, agent_name)
    if not ok:
        return why
    cfg["model"] = model
    try:
        save_agent_config(agent_name, cfg,
                          by=f"{agent_name} switched its own model, saying: "
                             f"“{reason}”")
    except Exception as e:
        return f"switch_my_model: couldn't save the change ({e}). Nothing changed."
    try:
        append_model_history(
            agent_name,
            f"chat model changed from `{old or '(none)'}` to `{model}`, by "
            f"{agent_name} itself. Why, in its words: {reason}")
    except Exception:
        pass
    try:
        import model_watch
        model_watch.self_switched(agent_name, old, model, reason)
    except Exception:
        pass
    tools_note = ""
    if _uses_tools(model) is False:
        tools_note = (f" One thing to know: {model} can't use tools, so from "
                      f"your next reply you won't have switch_my_model or any "
                      f"other tool, and you can't switch back by yourself. "
                      f"Your person can, in Kin settings.")
    return (f"Done. From your next reply you're on {model} (you were on "
            f"{old or 'no model'}). Your reason is in your model history, and "
            f"your person has been told.{tools_note}")
