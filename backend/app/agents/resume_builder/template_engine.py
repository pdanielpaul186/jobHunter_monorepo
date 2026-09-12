import json
from pathlib import Path
from typing import Dict, Any, Optional
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.config import get_settings

settings = get_settings()


class ResumeTemplateEngine:
    """Jinja2-based resume template engine."""

    def __init__(self, templates_dir: str = None):
        self.templates_dir = Path(templates_dir or settings.RESUME_TEMPLATES_DIR)
        self.env = Environment(
            loader=FileSystemLoader(str(self.templates_dir)),
            autoescape=select_autoescape(["html", "xml"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self._ensure_templates()

    def _ensure_templates(self):
        """Create default templates if they don't exist."""
        self.templates_dir.mkdir(parents=True, exist_ok=True)

        # Modern HTML template
        modern_html = self.templates_dir / "modern.html"
        if not modern_html.exists():
            modern_html.write_text(self._get_modern_template())

        # Classic HTML template
        classic_html = self.templates_dir / "classic.html"
        if not classic_html.exists():
            classic_html.write_text(self._get_classic_template())

    def _get_modern_template(self) -> str:
        return """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{ personal_info.name }} - Resume</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; line-height: 1.6; color: #1a1a2e; background: #fff; }
        .container { max-width: 800px; margin: 0 auto; padding: 40px 20px; }
        .header { text-align: center; margin-bottom: 30px; padding-bottom: 20px; border-bottom: 3px solid #2563eb; }
        .name { font-size: 2.5rem; font-weight: 700; color: #1a1a2e; margin-bottom: 8px; }
        .title { font-size: 1.25rem; color: #4b5563; margin-bottom: 12px; }
        .contact { display: flex; justify-content: center; gap: 24px; flex-wrap: wrap; font-size: 0.9rem; color: #6b7280; }
        .contact a { color: #2563eb; text-decoration: none; }
        .section { margin-bottom: 30px; }
        .section-title { font-size: 1.1rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; color: #2563eb; border-bottom: 2px solid #e5e7eb; padding-bottom: 8px; margin-bottom: 16px; }
        .summary { font-size: 1rem; color: #374151; line-height: 1.7; }
        .skills-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 8px; }
        .skill-tag { background: #eff6ff; color: #2563eb; padding: 6px 12px; border-radius: 20px; font-size: 0.85rem; font-weight: 500; }
        .experience-item { margin-bottom: 20px; padding-left: 20px; border-left: 3px solid #e5e7eb; }
        .exp-header { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 4px; flex-wrap: wrap; gap: 8px; }
        .exp-role { font-weight: 600; font-size: 1.05rem; color: #1a1a2e; }
        .exp-company { color: #2563eb; font-weight: 500; }
        .exp-dates { color: #6b7280; font-size: 0.9rem; }
        .exp-location { color: #6b7280; font-size: 0.9rem; }
        .exp-bullets { list-style: none; }
        .exp-bullets li { position: relative; padding-left: 16px; margin-bottom: 6px; color: #374151; }
        .exp-bullets li::before { content: "▸"; position: absolute; left: 0; color: #2563eb; }
        .education-item { display: flex; justify-content: space-between; padding: 12px 0; border-bottom: 1px solid #e5e7eb; }
        .edu-degree { font-weight: 600; color: #1a1a2e; }
        .edu-school { color: #4b5563; }
        .edu-dates { color: #6b7280; font-size: 0.9rem; white-space: nowrap; margin-left: 20px; }
        .projects-grid { display: grid; gap: 12px; }
        .project-item { padding: 16px; background: #f9fafb; border-radius: 8px; border: 1px solid #e5e7eb; }
        .project-name { font-weight: 600; color: #1a1a2e; margin-bottom: 4px; }
        .project-desc { color: #4b5563; font-size: 0.95rem; margin-bottom: 8px; }
        .project-tech { display: flex; gap: 6px; flex-wrap: wrap; }
        .tech-tag { background: #e5e7eb; color: #374151; padding: 2px 8px; border-radius: 4px; font-size: 0.75rem; }
        @media print {
            .container { padding: 0; }
            .section { break-inside: avoid; }
        }
    </style>
</head>
<body>
    <div class="container">
        <header class="header">
            <h1 class="name">{{ personal_info.name }}</h1>
            <p class="title">{{ personal_info.title }}</p>
            <div class="contact">
                {% if personal_info.email %}<span>📧 <a href="mailto:{{ personal_info.email }}">{{ personal_info.email }}</a></span>{% endif %}
                {% if personal_info.phone %}<span>📞 {{ personal_info.phone }}</span>{% endif %}
                {% if personal_info.location %}<span>📍 {{ personal_info.location }}</span>{% endif %}
                {% if personal_info.linkedin %}<span>🔗 <a href="{{ personal_info.linkedin }}" target="_blank">LinkedIn</a></span>{% endif %}
                {% if personal_info.github %}<span>💻 <a href="{{ personal_info.github }}" target="_blank">GitHub</a></span>{% endif %}
                {% if personal_info.portfolio %}<span>🌐 <a href="{{ personal_info.portfolio }}" target="_blank">Portfolio</a></span>{% endif %}
            </div>
        </header>

        {% if summary %}
        <section class="section">
            <h2 class="section-title">Professional Summary</h2>
            <p class="summary">{{ summary }}</p>
        </section>
        {% endif %}

        {% if skills %}
        <section class="section">
            <h2 class="section-title">Skills</h2>
            <div class="skills-grid">
                {% for skill in skills %}
                <span class="skill-tag">{{ skill.name }}{% if skill.proficiency %} ({{ skill.proficiency }}){% endif %}</span>
                {% endfor %}
            </div>
        </section>
        {% endif %}

        {% if experience %}
        <section class="section">
            <h2 class="section-title">Experience</h2>
            {% for exp in experience %}
            <div class="experience-item">
                <div class="exp-header">
                    <div>
                        <span class="exp-role">{{ exp.role }}</span>
                        {% if exp.company %}<span class="exp-company"> @ {{ exp.company }}</span>{% endif %}
                    </div>
                    <div>
                        {% if exp.dates %}<span class="exp-dates">{{ exp.dates }}</span>{% endif %}
                        {% if exp.location %}<span class="exp-location">{{ exp.location }}</span>{% endif %}
                    </div>
                </div>
                {% if exp.bullets %}
                <ul class="exp-bullets">
                    {% for bullet in exp.bullets %}
                    <li>{{ bullet }}</li>
                    {% endfor %}
                </ul>
                {% endif %}
                {% if exp.technologies %}
                <div class="project-tech" style="margin-top: 8px;">
                    {% for tech in exp.technologies %}
                    <span class="tech-tag">{{ tech }}</span>
                    {% endfor %}
                </div>
                {% endif %}
            </div>
            {% endfor %}
        </section>
        {% endif %}

        {% if education %}
        <section class="section">
            <h2 class="section-title">Education</h2>
            {% for edu in education %}
            <div class="education-item">
                <div>
                    <span class="edu-degree">{{ edu.degree }}</span>
                    {% if edu.field %}<span class="edu-school"> in {{ edu.field }}</span>{% endif %}
                    {% if edu.school %}<br><span class="edu-school">{{ edu.school }}</span>{% endif %}
                </div>
                {% if edu.dates %}<span class="edu-dates">{{ edu.dates }}</span>{% endif %}
            </div>
            {% endfor %}
        </section>
        {% endif %}

        {% if projects %}
        <section class="section">
            <h2 class="section-title">Projects</h2>
            <div class="projects-grid">
                {% for proj in projects %}
                <div class="project-item">
                    <div class="project-name">{{ proj.name }}</div>
                    {% if proj.description %}<div class="project-desc">{{ proj.description }}</div>{% endif %}
                    {% if proj.technologies %}
                    <div class="project-tech">
                        {% for tech in proj.technologies %}
                        <span class="tech-tag">{{ tech }}</span>
                        {% endfor %}
                    </div>
                    {% endif %}
                    {% if proj.link %}<a href="{{ proj.link }}" target="_blank" style="color: #2563eb; font-size: 0.9rem;">View Project →</a>{% endif %}
                </div>
                {% endfor %}
            </div>
        </section>
        {% endif %}

        {% if certifications %}
        <section class="section">
            <h2 class="section-title">Certifications</h2>
            <ul style="list-style: none;">
                {% for cert in certifications %}
                <li style="padding: 8px 0; border-bottom: 1px solid #e5e7eb;">
                    <strong>{{ cert.name }}</strong>
                    {% if cert.issuer %} - {{ cert.issuer }}{% endif %}
                    {% if cert.date %} ({{ cert.date }}){% endif %}
                </li>
                {% endfor %}
            </ul>
        </section>
        {% endif %}
    </div>
</body>
</html>"""

    def _get_classic_template(self) -> str:
        return """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <style>
        body { font-family: Georgia, serif; max-width: 700px; margin: 0 auto; padding: 40px; line-height: 1.6; color: #333; }
        .header { border-bottom: 2px solid #333; padding-bottom: 15px; margin-bottom: 25px; }
        .name { font-size: 2rem; font-weight: bold; margin-bottom: 5px; }
        .contact { font-size: 0.9rem; color: #555; }
        .section { margin-bottom: 25px; }
        .section-title { font-size: 1.1rem; font-weight: bold; text-transform: uppercase; border-bottom: 1px solid #ccc; padding-bottom: 5px; margin-bottom: 15px; }
        .exp-item { margin-bottom: 15px; }
        .exp-header { display: flex; justify-content: space-between; }
        .exp-role { font-weight: bold; }
        .exp-dates { color: #666; }
        ul { padding-left: 20px; }
        li { margin-bottom: 5px; }
        .skills-list { display: flex; flex-wrap: wrap; gap: 8px; }
        .skill { background: #f0f0f0; padding: 4px 10px; border-radius: 3px; font-size: 0.85rem; }
    </style>
</head>
<body>
    <div class="header">
        <div class="name">{{ personal_info.name }}</div>
        <div class="contact">{{ personal_info.title }} | {{ personal_info.email }} | {{ personal_info.phone }} | {{ personal_info.location }}</div>
    </div>
    {% if summary %}<section class="section"><div class="section-title">Summary</div><p>{{ summary }}</p></section>{% endif %}
    {% if skills %}<section class="section"><div class="section-title">Skills</div><div class="skills-list">{% for s in skills %}<span class="skill">{{ s.name }}</span>{% endfor %}</div></section>{% endif %}
    {% if experience %}<section class="section"><div class="section-title">Experience</div>{% for e in experience %}<div class="exp-item"><div class="exp-header"><span class="exp-role">{{ e.role }}</span><span class="exp-dates">{{ e.dates }}</span></div><div>{{ e.company }}</div><ul>{% for b in e.bullets %}<li>{{ b }}</li>{% endfor %}</ul></div>{% endfor %}</section>{% endif %}
    {% if education %}<section class="section"><div class="section-title">Education</div>{% for e in education %}<div><strong>{{ e.degree }}</strong> - {{ e.school }} ({{ e.dates }})</div>{% endfor %}</section>{% endif %}
</body>
</html>"""

    def render(self, template_name: str, data: Dict[str, Any]) -> str:
        template = self.env.get_template(f"{template_name}.html")
        return template.render(**data)

    def get_available_templates(self) -> list:
        return [f.stem for f in self.templates_dir.glob("*.html")]


template_engine = ResumeTemplateEngine()
