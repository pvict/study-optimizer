"""Gesto explícito adicional nos testes dos formulários protegidos."""
def confirm_action(app):
    assert not app.exception
    return app.button(key='action_confirm').click().run()

def review_study(app):
    quick=next((b for b in app.button if b.key=='study_quick_review'),None)
    if quick is not None:return quick.click().run()
    return next(b for b in app.button if b.label=='Salvar resultado e atualizar meu plano').click().run()
