# Repli quand Helm ne décide plus (R12)

Helm tourne dans Home Assistant. S'il plante, il le signale lui-même après
15 min sans décision (notification « Helm ne décide plus »). Si l'intégration
entière est arrêtée, il ne peut rien dire : cette automatisation, hors de
Helm, prend le relais.

- Elle remet la batterie en `smart_matching` à 6 h si aucune décision n'a été prise depuis 15 min.
- Elle alerte quand la dernière décision a plus de 15 min.

Si Home Assistant entier est arrêté, la batterie garde son dernier mode. Au
pire, un jour rouge passe sans décharge (environ 1 €).

```yaml
alias: Helm – repli
description: R12 de l'ADR-001. Batterie en suivi du compteur à 6 h si Helm est muet.
mode: single
triggers:
  - trigger: time
    at: "06:00:00"
    id: morning
  - trigger: template
    value_template: >
      {{ states('sensor.helm_last_decision') in ['unavailable', 'unknown']
         or now() - (states('sensor.helm_last_decision') | as_datetime(now()))
            > timedelta(minutes=15) }}
    for: { minutes: 1 }
    id: silent
conditions:
  - condition: template
    value_template: >
      {{ states('sensor.helm_last_decision') in ['unavailable', 'unknown']
         or now() - (states('sensor.helm_last_decision') | as_datetime(now()))
            > timedelta(minutes=15) }}
actions:
  - choose:
      - conditions: [{ condition: trigger, id: morning }]
        sequence:
          - action: select.select_option
            target: { entity_id: select.zendure_solarflow_2400_ac_operation_mode }
            data: { option: smart_matching }
  - action: persistent_notification.create
    data:
      title: Helm
      notification_id: helm_fallback
      message: >
        Aucune décision de Helm depuis plus de 15 min.
        {% if trigger.id == 'morning' %}Batterie remise en suivi du compteur.{% endif %}
```

Le modèle `now()` est réévalué chaque minute, donc la détection fonctionne
même sans changement d'état du capteur.
