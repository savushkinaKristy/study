from django.http import HttpRequest, HttpResponse
from django.shortcuts import render, get_object_or_404
from django.utils import timezone
from .models import Post, Category


def index(request: HttpRequest) -> HttpResponse:
    #  Выводятся пять последних публикаций.
    post_list = Post.objects.filter(
        #  __lte это раньше или равно
        #  текущего времени(timezone.now())
        pub_date__lte=timezone.now(),
        is_published=True,
        #  у категории, к которой принадлежит публикация,
        #  значение поля is_published равно True
        category__is_published=True
    ).order_by('-pub_date')[:5]  # новые выше, оставить пять
    return render(
        request,
        'blog/index.html',
        {'post_list': post_list}
    )


def post_detail(request: HttpRequest, post_id: int) -> HttpResponse:
    post = get_object_or_404(
        Post,  # Ищем запись в модели публикаций
        pk=post_id,  # По первичному ключу из адреса страницы
        pub_date__lte=timezone.now(),
        is_published=True,
        category__is_published=True
    )
    return render(request, 'blog/detail.html',
                  {'post': post})


def category_posts(request: HttpRequest, category_slug: str) -> HttpResponse:
    #  category_slug приходит из URL.
    #  Если категория не опубликована или не найдена, Django вернёт 404.
    category = get_object_or_404(
        Category,
        slug=category_slug,
        is_published=True
    )
    post_list = Post.objects.filter(
        #  принадлежит выбранной категории
        category=category,
        is_published=True,
        #  дата публикации — не позже текущего времени
        pub_date__lte=timezone.now(),
    )
    return render(request,
                  'blog/category.html',
                  {
                      'category': category,
                      'post_list': post_list
                  })
