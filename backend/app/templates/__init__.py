"""Hotspot template management bounded context.

Owns the *database-backed* catalogue of hotspot HTML pages. The static files in
`app/templates/hotspot/public/` are only the seed source: on first boot they are
imported into `hotspot_templates`, and from then on the database is the source
of truth for view/edit/apply.
"""

from __future__ import annotations
